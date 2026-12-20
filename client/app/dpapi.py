"""Windows DPAPI 加密/解密工具
使用 Windows 原生数据保护 API（CryptProtectData / CryptUnprotectData），
密文绑定当前 Windows 用户账户，换机器或换用户均无法解密。
纯 ctypes 实现，零外部依赖。
"""  # 系统负责保管加密用的密钥

# Windows DPAPI 封装：加密内容绑定当前 Windows 用户，迁移到其他用户时不能直接解密。
import base64  # 在二进制数据和可保存的文本之间转换
import ctypes  # 从 Python 调用 Windows 接口
import ctypes.wintypes  # 按 Windows 的约定指定字段类型
from pathlib import Path  # 用于表示文件路径，这里暂未用到

# ---------------------------------------------------------------------------
# DPAPI 常量
# ---------------------------------------------------------------------------
CRYPTPROTECT_UI_FORBIDDEN = 0x1  # 禁止系统弹出确认框
CRYPTPROTECT_LOCAL_MACHINE = 0x4  # 可选的整机保护标志，这里没有启用


class DATA_BLOB(ctypes.Structure):  # 按 Windows 要求打包一段二进制数据
    _fields_ = [  # 字段顺序要和系统接口一致
        ("cbData", ctypes.wintypes.DWORD),  # 数据占多少字节
        ("pbData", ctypes.POINTER(ctypes.c_char)),  # 第一个字节存在哪儿
    ]  # 两项合起来描述同一块内存


def encrypt(plaintext: str) -> str:  # 把明文变成方便保存的密文
    """使用 Windows DPAPI 加密字符串，返回 base64 密文。
    密文仅能被 当前 Windows 用户 在 当前机器 上解密。
    """  # 换账户运行时要重新配置
    _crypt32 = ctypes.windll.crypt32  # 从这里调用系统加密接口
    _kernel32 = ctypes.windll.kernel32  # 用它释放系统分配的内存

    data_bytes = plaintext.encode("utf-8")  # 先把文字换成 UTF-8 字节
    blob_in = DATA_BLOB()  # 准备输入数据
    blob_in.cbData = len(data_bytes)  # 按字节数算长度
    blob_in.pbData = ctypes.cast(  # 把缓冲区地址交给系统
        ctypes.create_string_buffer(data_bytes, len(data_bytes)),  # 留出刚好能装下输入的空间
        ctypes.POINTER(ctypes.c_char),  # 按字节指针来读
    )  # 输入地址准备好了
    blob_out = DATA_BLOB()  # 系统会把密文写到这里

    if not _crypt32.CryptProtectData(  # 请 Windows 加密这段数据
        ctypes.byref(blob_in),  # 传入明文所在的位置
        "DeepSeekRelaySecrets",  # 给这份数据起个识别名
        None,  # 不额外添加随机数据
        None,  # 系统保留的参数必须留空
        None,  # 不用自定义提示框
        CRYPTPROTECT_UI_FORBIDDEN,  # 加密时不打扰用户
        ctypes.byref(blob_out),  # 接收密文地址和长度
    ):  # 返回零表示加密失败
        raise OSError("DPAPI 加密失败")  # 让调用方知道这次没加密成功

    result = ctypes.string_at(blob_out.pbData, blob_out.cbData)  # 把密文复制到 Python 里
    _kernel32.LocalFree(blob_out.pbData)  # 复制完就归还系统内存
    return base64.b64encode(result).decode()  # 用 Base64 转成能放进配置文件的文本


def decrypt(encrypted_b64: str) -> str:  # 读回当前用户之前保存的密文
    """使用 Windows DPAPI 解密 base64 密文，返回明文。
    如果当前用户/机器与加密时不同，解密将失败。
    """  # 解密依赖原来的 Windows 用户环境
    _crypt32 = ctypes.windll.crypt32  # 加载系统解密接口
    _kernel32 = ctypes.windll.kernel32  # 用它归还解密时分配的内存

    data_bytes = base64.b64decode(encrypted_b64)  # 去掉 Base64 包装，拿到密文字节
    blob_in = DATA_BLOB()  # 准备传入密文
    blob_in.cbData = len(data_bytes)  # 记录密文的实际长度
    blob_in.pbData = ctypes.cast(  # 把存放密文的地址交给系统
        ctypes.create_string_buffer(data_bytes, len(data_bytes)),  # 将原始字节复制进缓冲区
        ctypes.POINTER(ctypes.c_char),  # 告诉系统按字节读取
    )  # 密文地址准备好了
    blob_out = DATA_BLOB()  # 留给系统填写明文地址和长度

    if not _crypt32.CryptUnprotectData(  # 请 Windows 解开这段密文
        ctypes.byref(blob_in),  # 传入密文的位置
        None,  # 无需取回加密时的识别名
        None,  # 和加密时一样不加额外数据
        None,  # 保留参数留空
        None,  # 不配置提示框
        CRYPTPROTECT_UI_FORBIDDEN,  # 解密过程不弹窗
        ctypes.byref(blob_out),  # 取回解密结果
    ):  # 返回零表示解密失败
        raise OSError("DPAPI 解密失败 —— 可能是不同用户或不同机器")  # 提醒检查 Windows 登录账户

    result = ctypes.string_at(blob_out.pbData, blob_out.cbData)  # 按实际长度复制明文
    _kernel32.LocalFree(blob_out.pbData)  # 释放系统分配的空间
    return result.decode("utf-8")  # 还原成原来的文字
