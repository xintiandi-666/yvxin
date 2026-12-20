"""将已验证的预览包正式发布，复用原始二进制文件，不重新构建。"""  # 把测试通过的那份安装包直接转为正式版
import argparse  # 从命令行读取待发布的版本号
import hashlib  # 核对文件的 SHA-256 校验值
import json  # 读取和写入发布清单
import re  # 检查版本号格式
import shutil  # 暂存新版文件并备份旧版
import tempfile  # 发布结束后自动清理临时目录
from pathlib import Path  # 拼接预览、发布和归档路径

ROOT = Path(__file__).resolve().parent  # 以这个脚本所在的目录为起点
SETUP = "YvxinAgent-Setup.exe"  # 安装程序的文件名
UNINSTALL = "YvxinAgent-Uninstall.exe"  # 独立卸载器的文件名
FILES = (UNINSTALL, "SHA256SUMS.txt", SETUP, "release.json")  # 按这个顺序替换，最后更新版本清单


def digest(path):  # 计算单个文件的校验值
    with path.open("rb") as stream:  # 按二进制方式打开，避免内容被转换
        return hashlib.file_digest(stream, "sha256").hexdigest()  # 算出 SHA-256，转成十六进制字符串


def verify(folder, version):  # 确认预览包和要发布的版本一致
    manifest = json.loads((folder / "release.json").read_text(encoding="utf8"))  # 读取预览包的版本清单
    sums = (folder / "SHA256SUMS.txt").read_text(encoding="utf8").splitlines()  # 把校验文件拆成一行一条
    if (manifest["version"] != version or manifest["sha256"] != digest(folder / SETUP)  # 先对照版本号和安装程序的校验值
            or sorted(sums) != sorted(f"{digest(folder / name)}  {name}" for name in (SETUP, UNINSTALL))):  # 再核对两个程序的校验记录，忽略先后顺序
        raise ValueError("版本或安装包校验失败")  # 有一项不符就停下
    return manifest  # 把核对过的清单交给发布流程


def publish(version, root=ROOT):  # 发布指定版本，并保留一份历史记录
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){2}", version):  # 版本号必须是用点分隔的三段数字
        raise ValueError("无效的版本号")  # 不符合格式就拒绝发布
    dist = root / "dist"  # 官网的下载目录
    current = json.loads((dist / "release.json").read_text(encoding="utf8"))["version"]  # 读取官网当前提供的版本
    if tuple(map(int, version.split("."))) <= tuple(map(int, current.split("."))):  # 按每段的数字比较，避免把 10 排在 2 前面
        raise ValueError("必须高于官网当前版本")  # 只允许发布更新的版本
    source = root / "preview" / version  # 找到这一版的预览文件
    archive = root / "releases" / f"{version}.json"  # 历史清单用版本号命名
    archive.parent.mkdir(exist_ok=True)  # 首次发布时创建归档目录
    with tempfile.TemporaryDirectory(dir=root) as temp:  # 在同一个根目录里临时存放待替换的文件
        stage = Path(temp)  # 把临时目录转成路径对象
        backup = stage / "backup"  # 给官网旧文件留一个备份位置
        backup.mkdir()  # 新建备份文件夹
        for name in FILES:  # 按照约定的列表逐个准备文件
            shutil.copy2(source / name, stage / name)  # 复制预览版，不动原来的测试包
            shutil.copy2(dist / name, backup / name)  # 备份对应的官网文件
        manifest = verify(stage, version)  # 核对准备好的副本
        (stage / "history.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")  # 先把要归档的清单也写好
        if archive.exists():  # 检查这个版本是否已有记录
            raise ValueError("发行记录已存在")  # 避免覆盖旧的发行记录
        changed = []  # 记下已经替换成功的文件
        try:  # 替换时出错就按记录恢复旧版
            # 清单最后切换。复制和哈希计算都在官网目录外完成。
            for name in FILES:  # 按既定顺序逐个切换
                (stage / name).replace(dist / name)  # 把准备好的副本移到官网下载目录
                changed.append(name)  # 记下刚才换过的文件
            (stage / "history.json").replace(archive)  # 全部换好才保存历史清单
        except OSError:  # 处理移动或替换文件时的系统错误
            for name in reversed(changed):  # 从最后换掉的文件开始恢复
                (backup / name).replace(dist / name)  # 把对应的备份放回原处
            raise  # 继续向外报告发布失败的原因
    return manifest  # 成功后返回这次发布的清单


if __name__ == "__main__":  # 直接执行脚本时才解析参数
    parser = argparse.ArgumentParser(description=__doc__)  # 用文件开头的说明作命令帮助
    parser.add_argument("version")  # 要求传入目标版本号
    print(publish(parser.parse_args().version))  # 执行发布并打印结果
