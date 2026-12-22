"""用户设置：以默认值为基础合并本地配置；文件缺失或损坏时仍能启动。"""  # 每次加载都从一套可用的设置开始

import json  # 读取和保存用户偏好
import math  # 检查缩放比例是不是有限数
import sys  # 判断当前是否在运行打包好的客户端
from pathlib import Path  # 查找设置文件和安装包里的服务地址

from .paths import data_dir  # 找到本机存放数据的位置

SETTINGS_FILE = data_dir() / "settings.json"  # 每个系统用户单独保存偏好

LOCAL_SERVER = "http://127.0.0.1:47821"  # 源码调试时连接本机服务


def default_server():  # 根据运行方式选择默认服务地址
    """发布版只读取打包时写入的公开地址，本地源码调试使用回环地址。"""  # 发布包自带服务地址
    if getattr(sys, "frozen", False):  # 打包成可执行文件后走这里
        return (Path(sys._MEIPASS) / "server-url.txt").read_text(encoding="utf-8").strip()  # 读出打包时写好的网址
    return LOCAL_SERVER  # 开发调试直接连本机


DEFAULTS = {  # 新用户第一次启动时用这些设置
    "server_url": default_server(),  # 自动选择服务器
    "theme": "dark",  # 没有保存过外观设置时先用深色主题
    "language": "zh-CN",  # 桌面客户端默认显示简体中文
    "working_dir": str(Path.home()),  # 从用户主目录开始
    "auto_approve_writes": False,  # 写文件前要先询问
    "last_model": "",  # 还没有选过模型
    "window": None,  # 暂时没有保存的窗口位置
    # 界面字号缩放：0.9 小 / 1.0 标准 / 1.15 大 / 1.3 特大
    "font_scale": 1.0,  # 文字按原字号显示
    "ui_scale": 1.0,  # 控件和间距用原尺寸
    "chat_scale": 1.0,  # 聊天正文不额外放大
}  # 加载时会用本地设置覆盖这些值

# 设置面板里可选的字号档位（显示名 -> 缩放因子）
FONT_SCALES = {  # 把字号选项换成缩放倍数
    "小": 0.9,  # 缩小一成
    "标准": 1.0,  # 保持原大小
    "大": 1.15,  # 放大 15%
    "特大": 1.3,  # 放大 30%
}  # 各档都相对原字号计算


def font_scale(data: dict) -> float:  # 读取全局文字大小
    """读取字号缩放因子，异常值一律回落 1.0。"""  # 配置有误时仍要能看清界面
    try:  # 兼容用字符串保存的数字
        value = float(data.get("font_scale", 1.0))  # 没有设置时按原大小
    except (TypeError, ValueError):  # 值没法转换成数字
        return 1.0  # 使用标准字号
    return min(1.5, max(0.8, value)) if math.isfinite(value) else 1.0  # 有效范围为 80% 到 150%，无效值用原尺寸


# 复制默认值再覆盖，保证旧版本配置缺少新字段时仍能读取。
def load() -> dict:  # 读取偏好并兼容旧版地址
    data = dict(DEFAULTS)  # 复制默认设置，避免改动原表
    if SETTINGS_FILE.exists():  # 有本地文件才尝试读取
        try:  # 设置文件可能不完整
            data.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))  # 用用户改过的值覆盖默认项
        except (OSError, json.JSONDecodeError):  # 文件读不出时沿用默认设置
            pass  # 保留最开始复制的默认设置
    # 老客户端会把默认回环地址一并写入设置。迁移时保留手动设置的其他服务器。
    url = data.get("server_url")  # 查看上次使用的网址
    if (not isinstance(url, str) or not url.strip()  # 缺少地址或只有空格时要重设
            or (not data.get("server_override") and url.rstrip("/").lower() in  # 用户没手动指定地址时才迁移旧设置
                (LOCAL_SERVER, "http://localhost:47821", "http://[::1]:47821",  # 识别几种本机回环地址
                 data.get("previous_default_server")))):  # 上个版本的默认地址也要跟着更新
        data["server_url"] = DEFAULTS["server_url"]  # 换成本次安装带的地址
    data["previous_default_server"] = DEFAULTS["server_url"]  # 记住本次默认值，下次升级时用来判断
    return data  # 交回合并好的设置


# 保存用户设置；敏感模型密钥由独立 keystore 模块管理。
def save(data: dict) -> None:  # 把偏好保存到本机
    SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")  # 保留中文并分行缩进，方便检查


def ui_scale(data: dict) -> float:  # 取界面尺寸的缩放比例
    """控件与间距大小独立于字体。"""  # 按钮等控件和字号可以分开调
    return _bounded_scale(data, "ui_scale", 0.85, 1.25)  # 限制在 85% 到 125% 之间


def chat_scale(data: dict) -> float:  # 取聊天区专用的文字比例
    """聊天正文独立缩放，不改变侧栏文字。"""  # 只影响聊天正文
    return _bounded_scale(data, "chat_scale", 0.8, 1.6)  # 允许在 80% 到 160% 之间调整


def _bounded_scale(data, key, low, high):  # 给不同的缩放项套用各自的范围
    try:  # 先检查数字能不能读取
        value = float(data.get(key, 1.0))  # 没设置时保持原尺寸
    except (ValueError, TypeError):  # 内容不是有效数字
        return 1.0  # 退回原尺寸
    return min(high, max(low, value)) if math.isfinite(value) else 1.0  # 把过大或过小的数值调到允许的边界
