"""在临时目录验证预览包不能自动生效、损坏或降级时不能发布。"""  # 在临时目录检查预览版何时能正式发布
import hashlib  # 计算文件或数据的摘要
import json  # 读写 JSON 数据
import sys  # 访问 Python 的运行参数和模块路径
import tempfile  # 把测试文件放在临时目录
import unittest  # 使用标准库的测试用例和断言
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import patch  # 临时替换被测代码的依赖

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "installer"))  # 从安装器目录加载发布工具
from publish_preview import SETUP, UNINSTALL, publish, verify  # 使用发布脚本的文件名、校验和发布函数


class PublishTests(unittest.TestCase):  # 检查主动发布、包损坏和发布回滚
    def setUp(self):  # 每个用例开始前重新准备环境
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))  # 给每次发布测试准备独立目录
        self.dist = self.root / "dist"  # 模拟正式发行目录
        self.preview = self.root / "preview/0.3.25"  # 把较新的包单独放在预览目录
        for folder, version in [(self.dist, "0.3.23"), (self.preview, "0.3.25")]:  # 分别准备一个旧正式版和一个新预览版
            folder.mkdir(parents=True)  # 连同上级路径一起建好
            sums = []  # 收集这次构建的文件摘要
            for name in (SETUP, UNINSTALL):  # 安装器和卸载器都要准备
                data = (name + version).encode()  # 用文件名和版本号模拟不同文件内容
                (folder / name).write_bytes(data)  # 写入对应的测试文件
                sums.append(hashlib.sha256(data).hexdigest() + "  " + name)  # 按校验清单格式记录摘要和文件名
            (folder / "SHA256SUMS.txt").write_text("\n".join(sums))  # 每个待校验文件占一行
            (folder / "release.json").write_text(json.dumps(dict(version=version, sha256=sums[0][:64])))  # 在发行清单里保存版本和安装器摘要

    def test_explicit_publish(self):  # 确认只有主动发布才会更新正式版
        verify(self.dist, "0.3.23")  # 有预览包时正式目录还应是旧版
        result = publish("0.3.25", self.root)  # 明确指定要发布的新版本
        self.assertEqual(result, verify(self.dist, "0.3.25"))  # 正式目录应通过新版校验
        self.assertEqual(result, verify(self.preview, "0.3.25"))  # 保留的预览包也应和发布结果一致
        with self.assertRaises(ValueError):  # 不允许再发布更低的版本
            publish("0.3.24", self.root)  # 尝试退到较早版本

    def test_corrupt_preview(self):  # 检查预览包损坏时能否阻止发布
        (self.preview / SETUP).write_bytes(b"broken")  # 改坏安装包但保留原有摘要
        with self.assertRaises(ValueError):  # 校验不通过应报错
            publish("0.3.25", self.root)  # 尝试发布损坏的版本
        verify(self.dist, "0.3.23")  # 确认旧正式版仍完整

    def test_locked_setup_rolls_back(self):  # 检查正式安装包被占用时能否回滚
        replace = Path.replace  # 先保存正常的文件替换操作
        def simulate_lock(src, dst):  # 只模拟指定文件被占用
            if dst == self.dist / SETUP:  # 操作目标为正式安装包时
                raise PermissionError()  # 模拟文件被锁定
            return replace(src, dst)  # 其余文件照常替换
        with patch.object(Path, "replace", simulate_lock), self.assertRaises(PermissionError):  # 安装包替换失败时应向外报告异常
            publish("0.3.25", self.root)  # 在文件锁定时发起发布
        verify(self.dist, "0.3.23")  # 失败后原来的正式版仍能通过校验
