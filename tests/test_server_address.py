"""检查构建的公开服务地址、旧设置迁移和手动覆盖。"""  # 检查客户端默认服务地址如何随升级变化
import json  # 读写 JSON 数据
import os  # 访问系统环境和路径
import sys  # 访问 Python 的运行参数和模块路径
import tempfile  # 把测试文件放在临时目录
import unittest  # 使用标准库的测试用例和断言
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import patch  # 临时替换被测代码的依赖

root = Path(__file__).resolve().parents[1]  # 找到项目根目录
sys.path[:0] = [str(root / "client"), str(root / "installer")]  # 同时加载客户端设置和构建脚本
from app import settings  # 使用客户端的设置读写逻辑
from build import public_server_url  # 读取打包时写入的服务地址


class ServerAddressTests(unittest.TestCase):  # 检查构建地址及用户的本地选择
    def setUp(self):  # 每个用例开始前重新准备环境
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))  # 给测试设置文件准备临时目录
        self.url = "http://192.168.50.10:47821"  # 用局域网地址模拟构建时的默认值
        self.file = self.folder / "settings.json"  # 指定本次使用的设置文件
        self.enterContext(patch.object(settings, "SETTINGS_FILE", self.file))  # 隔离用户真正的客户端配置
        self.enterContext(patch.dict(settings.DEFAULTS, server_url=self.url))  # 临时换成测试用的默认地址

    def test_build_rejects_local_or_private_configuration(self):  # 检查打包前会排除哪些不合适的地址
        for url in ("http://localhost:47821", "http://127.0.0.1", "http://0.0.0.0",  # 尝试本机回环和监听所有网卡的地址
                    "http://[::1]", "https://user:pass@example.org", "https://example.org/?key=x"):  # 也覆盖 IPv6 回环、带密码和查询参数的地址
            with self.subTest(url=url), patch.dict(os.environ, PUBLIC_BASE_URL=url):  # 逐个把待查地址放进构建环境
                with self.assertRaises(ValueError):  # 这些值都应被拒绝
                    public_server_url()  # 执行实际的打包地址检查

    def test_bundle_uses_only_public_origin(self):  # 检查打包后怎样读取服务地址
        with patch.dict(os.environ, PUBLIC_BASE_URL=self.url + "/"):  # 模拟配置中地址末尾多了斜杠
            (self.folder / "server-url.txt").write_text(public_server_url(), encoding="utf8")  # 按构建脚本的结果写出地址文件
        with patch.object(sys, "frozen", True, create=True), patch.object(  # 模拟程序正在打包环境运行
                sys, "_MEIPASS", str(self.folder), create=True):  # 把解包目录指向测试文件夹
            self.assertEqual(settings.default_server(), self.url)  # 客户端应读到去掉末尾斜杠的地址

    def test_new_and_old_install(self):  # 检查全新安装和旧版升级
        self.assertEqual(settings.load()["server_url"], self.url)  # 没有设置文件时采用构建的默认值
        for old in (settings.LOCAL_SERVER, "http://localhost:47821/"):  # 覆盖两种旧版本机地址
            self.file.write_text(json.dumps(dict(server_url=old, theme="dark")))  # 写入带深色主题的旧配置
            data = settings.load()  # 按正常启动流程加载
            self.assertEqual(data["server_url"], self.url)  # 旧地址应迁移到构建指定的服务
            self.assertEqual(data["theme"], "dark")  # 迁移不能重置用户主题
        settings.save(data)  # 保存迁移后的结果
        with patch.dict(settings.DEFAULTS, server_url="https://new.example.org"):  # 模拟下一版安装包更换默认服务
            self.assertEqual(settings.load()["server_url"], "https://new.example.org")  # 未手动指定时应跟随新版默认值

    def test_manual_address_survives_update(self):  # 检查用户手动选择的地址能否留下
        for url, manual in (("https://custom.example.org", False), (settings.LOCAL_SERVER, True)):  # 覆盖自定义域名和主动选择的本机地址
            settings.save(dict(server_url=url, server_override=manual))  # 保存地址和手动覆盖标记
            self.assertEqual(settings.load()["server_url"], url)  # 重新读取后应保留用户的选择
