"""路径约定。

- 程序目录：安装目录（开发时为 client/）
- 对话记录：%APPDATA%/YvxinAgent/agent-talking
- 本机配置：%APPDATA%/YvxinAgent（API Key 经 DPAPI 加密）
"""  # 运行文件和用户数据分开放

# 安装目录只读取程序资源；日志、设置和对话写入用户数据目录，避免 Program Files 写入权限错误。

import os  # 找到当前用户的应用数据目录
import sys  # 区分直接跑源码和运行安装包里的程序
import shutil  # 迁移旧版对话时只复制文件
import logging  # 记录运行情况和异常
from pathlib import Path  # 用统一的路径写法定位文件


# 返回程序所在目录，不把它当作用户数据写入目录。
def install_dir() -> Path:  # 找到程序所在的文件夹
    if getattr(sys, "frozen", False):  # 打包成可执行文件后走这里
        return Path(sys.executable).resolve().parent  # 取可执行文件所在目录
    return Path(__file__).resolve().parents[1]  # 直接跑源码时回到 client 目录


# 创建当前用户可写的数据目录，避免要求管理员权限。
def data_dir() -> Path:  # 找当前用户保存设置的位置
    base = Path(os.environ.get("APPDATA", Path.home()))  # 优先用应用数据目录，找不到就用用户主目录
    path = base / "YvxinAgent"  # 单独建一个应用文件夹
    path.mkdir(parents=True, exist_ok=True)  # 首次使用时自动建好目录
    return path  # 后面保存配置都用这个位置


# 旧对话仅在目标文件不存在时迁移；迁移失败留待下次重试。
def talk_dir() -> Path:  # 找到对话目录，顺便迁移旧记录
    path = data_dir() / "agent-talking"  # 新记录随用户数据保存
    path.mkdir(parents=True, exist_ok=True)  # 没有这个目录就创建
    marker = path / ".migrated"  # 用这个文件标记迁移完成
    legacy = install_dir() / "agent-talking"  # 旧版本把对话放在安装目录
    if not marker.exists() and legacy.is_dir():  # 没迁移过且能找到旧目录才动手
        try:  # 复制失败时要保留重试机会
            for old in legacy.glob("*.json"):  # 逐个查找旧的对话文件
                if not (path / old.name).exists():  # 新目录已有同名文件就跳过
                    shutil.copyfile(old, path / old.name)  # 只复制，保留原文件
            marker.touch()  # 全部成功后留下完成标记
        except OSError as exc:  # 磁盘或权限问题可能导致复制失败
            logging.getLogger("yvxin-agent").warning("旧对话迁移暂未完成：%s", exc)  # 记下原因，下次再试
    return path  # 始终使用新的对话目录


def log_dir() -> Path:  # 给客户端日志找个固定位置
    path = data_dir() / "logs"  # 放在用户数据目录下面
    path.mkdir(parents=True, exist_ok=True)  # 第一次写日志前建好目录
    return path  # 交给日志模块使用


# 兼容 PyInstaller 资源目录与源码开发目录。
def asset(name: str) -> Path:  # 按文件名查找随程序分发的资源
    # 打包后资源在 _MEIPASS；开发时在 client/assets 或项目 assets
    if getattr(sys, "_MEIPASS", None):  # 先检查打包工具的解压目录
        return Path(sys._MEIPASS) / "assets" / name  # 从包内取图标等文件
    project = Path(__file__).resolve().parents[2]  # 源码运行时找到项目根目录
    for candidate in (Path(__file__).resolve().parents[1] / "assets" / name,  # 优先查客户端自己的资源目录
                      project / "assets" / name,  # 再查项目共用的资源目录
                      project / "src" / "assets" / name,  # 兼容放在 src 下的图标
                      project / name):  # 最后看看项目根目录
        if candidate.exists():  # 找到了可用的位置
            return candidate  # 用第一个找到的文件
    return project / "assets" / name  # 都没找到时给出默认位置


ICON_PATH = asset("app_icon.ico")  # 提前找好窗口图标
