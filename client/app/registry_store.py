"""登录态写入 Windows 注册表（HKCU），实现免重复登录。

令牌写入前再做一层 DPAPI 加密：即使有人读到注册表，也无法在别的机器/用户下使用。
卸载程序会删除 HKCU\\Software\\YvxinAgent 整棵子树。
"""  # 每个 Windows 用户单独保存登录信息

# 注册表保存设备标识和登录状态；令牌读取同时兼容旧版本格式。

import uuid  # 生成不易重复的编号

import winreg  # 把登录信息保存在当前用户的注册表里

from .dpapi import decrypt, encrypt  # 让 Windows 帮当前用户加解密

ROOT = r"Software\YvxinAgent"  # 当前用户注册表里的应用位置


def _open(write: bool = False):  # 打开应用自己的注册表项
    access = winreg.KEY_READ | (winreg.KEY_WRITE if write else 0)  # 只有写入时才多申请写权限
    return winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, ROOT, 0, access)  # 找不到就创建，不影响其他系统用户


def get(name: str, default: str = "") -> str:  # 按名称读一个设置
    try:  # 注册表项可能还不存在
        with _open() as key:  # 用完自动关掉句柄
            value, _ = winreg.QueryValueEx(key, name)  # 只取值，忽略注册表类型
            return str(value)  # 按字符串交给调用方
    except OSError:  # 读取失败或这个值还没写过
        return default  # 使用调用方给的默认值


def set_value(name: str, value: str) -> None:  # 新增或覆盖一个设置
    with _open(write=True) as key:  # 这次需要写入权限
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, str(value))  # 统一按普通字符串保存


def delete(name: str) -> None:  # 删除指定设置
    try:  # 值可能已经不存在
        with _open(write=True) as key:  # 以可写方式打开
            winreg.DeleteValue(key, name)  # 只删这个名字对应的值
    except OSError:  # 删除失败也不打断退出流程
        pass  # 值不存在时也可以继续清理其他项


def device_id() -> str:  # 同一用户下尽量沿用原来的设备编号
    value = get("DeviceId")  # 先看本机有没有记过
    if not value:  # 第一次使用还没有编号
        value = uuid.uuid4().hex  # 随机生成一个新编号
        set_value("DeviceId", value)  # 下次登录继续用它
    return value  # 把设备编号交给登录流程


def device_name() -> str:  # 取账号页显示的设备名
    import socket  # 用系统接口查询电脑名

    return get("DeviceName") or socket.gethostname()[:100]  # 用户没起名字就取电脑名，最多 100 个字符


def save_tokens(access: str, refresh: str, email: str) -> None:  # 保存下次自动登录需要的信息
    set_value("AccessToken", encrypt(access))  # 访问令牌加密后再写
    set_value("RefreshToken", encrypt(refresh))  # 续期凭据也要加密
    set_value("AccountEmail", email)  # 记住上次登录的邮箱
    set_value("RememberLogin", "1")  # 打开记住登录的开关


def _decrypt_or_plain(value: str) -> str:  # 兼容旧版直接保存的文本
    if not value:  # 本机没有记录
        return ""  # 返回空值，省去解密
    try:  # 先按新版密文读取
        return decrypt(value)  # 用当前 Windows 账户解密
    except OSError:  # 旧版记录可能无法解密
        return value  # 保留原值供旧数据使用


def get_tokens() -> tuple[str, str, str]:  # 一次取出本地保存的三项信息
    return (get("AccessToken"), get("RefreshToken"), get("AccountEmail"))  # 这里原样返回，令牌可能仍是密文


def access_token() -> str:  # 取平时访问接口用的令牌
    return _decrypt_or_plain(get("AccessToken"))  # 读出来后按存储格式处理


def refresh_token() -> str:  # 取用来续期的令牌
    return _decrypt_or_plain(get("RefreshToken"))  # 如有需要先解密


def clear_tokens() -> None:  # 退出登录时清除本地账号信息
    for name in ("AccessToken", "RefreshToken", "AccountEmail", "RememberLogin"):  # 只清理登录相关的值，保留设备编号
        delete(name)  # 逐项从注册表里移除


def remember_login() -> bool:  # 查看下次能否尝试自动登录
    return get("RememberLogin") == "1"  # 只有明确记为 1 才算开启
