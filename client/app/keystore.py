"""API Key 本地加密存储（Windows DPAPI，绑定本机本用户）。"""  # 每个模型厂商的密钥分开保存

# 模型密钥的存取入口；持久化通过 DPAPI 加密，调用方只接触解密后的密钥字典。

import json  # 按厂商保存加密后的密钥

from .dpapi import decrypt, encrypt  # 让 Windows 帮当前用户加解密
from .paths import data_dir  # 找到本机存放数据的位置

KEYS_FILE = data_dir() / "api_keys.enc"  # 密文文件放在当前用户的数据目录


def load_keys() -> dict:  # 读出各厂商的密钥
    if not KEYS_FILE.exists():  # 用户还没保存过密钥
        return {}  # 当作一把密钥都没填
    try:  # 文件损坏或换了系统账户都可能读不到
        raw = json.loads(KEYS_FILE.read_text(encoding="utf-8"))  # 先读出厂商和密文的对应关系
        return {k: decrypt(v) for k, v in raw.items()}  # 逐条交给 Windows 解密
    except Exception:  # 文件读取或解密过程中出了问题
        return {}  # 读取失败也允许打开设置


def save_keys(keys: dict) -> None:  # 保存用户填写的密钥
    payload = {k: encrypt(v) for k, v in keys.items() if v}  # 跳过空值，其余逐个加密
    KEYS_FILE.write_text(json.dumps(payload), encoding="utf-8")  # 只把加密后的内容写入文件


def get_key(provider: str) -> str:  # 按厂商取需要的那一把
    return load_keys().get(provider, "")  # 没配置就返回空字符串
