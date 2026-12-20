"""服务端配置 —— 敏感项一律不写入源码。

优先级：环境变量 > secrets.enc（Windows DPAPI 加密）> .env（仅非敏感项）。
部署到 Linux 时改用环境变量或密钥管理服务，secrets.enc 仅适用于本机 Windows。
"""  # 这里说明各类配置的来源和适用环境

# 集中读取环境变量和加密配置；业务代码通过本模块访问配置，避免重复解析与明文散落。

import json  # 读写保存密文的 JSON 文件
import os  # 读取进程环境变量
import secrets  # 生成随机密钥
import tempfile  # 先把配置写到临时目录
import threading  # 防止多个请求同时改配置
import crypto_util  # 保存前用系统接口加密配置值
from pathlib import Path  # 从脚本位置找到配置文件

from crypto_util import decrypt as _dpapi_decrypt  # 给解密函数起个本地名字，标明它使用 Windows DPAPI

BASE_DIR = Path(__file__).resolve().parent  # 服务端代码和密钥文件所在的目录
ROOT_DIR = BASE_DIR.parent  # 再往上一级就是项目根目录


# ---------------------------------------------------------------------------
# .env（只放非敏感项）
# ---------------------------------------------------------------------------
def _load_dotenv():  # 把项目里的环境配置补到当前进程
    env_path = ROOT_DIR / ".env"  # 只在项目根目录查找 .env
    if not env_path.exists():  # 部署时可以不提供这个文件
        return  # 没找到就沿用现有环境变量
    for line in env_path.read_text(encoding="utf-8").splitlines():  # 按 UTF-8 读取，每次处理一行
        line = line.strip()  # 先去掉行首和行尾的空白
        if not line or line.startswith("#") or "=" not in line:  # 识别空行、注释和缺少等号的行
            continue  # 这些行不作为配置读取
        key, _, value = line.partition("=")  # 只用第一个等号分隔，保留值里的等号
        key, value = key.strip(), value.strip().strip('"').strip("'")  # 清掉多余空白和值两侧的引号
        if key and key not in os.environ:  # 名称不能为空，且不能覆盖已有环境变量
            os.environ[key] = value  # 把缺少的这一项补进当前进程


_load_dotenv()  # 先加载环境配置，下面各项才能直接读取


# ---------------------------------------------------------------------------
# DPAPI 密钥文件
# ---------------------------------------------------------------------------
def _load_encrypted_secrets() -> dict:  # 从本机密钥文件取出可以使用的配置
    path = BASE_DIR / "secrets.enc"  # 密文文件和服务端脚本放在一起
    if not path.exists():  # 尚未初始化本机密钥时
        return {}  # 返回空表，还可以从环境变量取值
    try:  # 读取和解密都可能失败
        raw = json.loads(path.read_text(encoding="utf-8"))  # 按配置名读出每一项密文
        return {k: _dpapi_decrypt(v) for k, v in raw.items()}  # 逐项解密，沿用原来的配置名
    except Exception:  # 文件内容无效或任一项解密失败时
        return {}  # 这一次不使用文件里的任何配置


_ENC = _load_encrypted_secrets()  # 启动时先把本机配置读进内存


# 后台的 SMTP 和上游密钥共用一把锁，防止并发更新覆盖其他密文。
settings_lock = threading.RLock()  # 同一线程可以重复拿这把锁


def save_local_settings(values):  # 保存后台允许修改的发件设置和模型密钥
    allowed = {"SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", *PROVIDER_KEYS.values()}  # 只接受这四项邮箱配置和已登记的厂商密钥
    if not values or not values.keys() <= allowed or not all(isinstance(v, str) and v for v in values.values()):  # 检查是否有内容、名称是否合法、值是否为非空字符串
        raise ValueError("不支持的配置项")  # 有一项不合要求就拒绝整次更新
    runtime = {k: int(v) if k == "SMTP_PORT" else v for k, v in values.items()}  # 运行时端口用整数，写文件时仍用原字符串
    _update_settings(values, runtime)  # 把文件内容和程序正在用的配置一起更新


def delete_provider_key(provider):  # 解绑一家模型厂商的本地密钥
    """只删除指定厂商的本地密钥，禁止删除 SMTP 或环境变量。"""  # 删除范围由下面的厂商名单限定
    setting = PROVIDER_KEYS[provider]  # 先按厂商找到对应的配置名
    if os.getenv(setting):  # 检查这一项是否由环境变量提供
        raise ValueError("环境变量管理的密钥不可在后台删除")  # 环境里仍有值时提示去配置来源修改
    _update_settings({}, {setting: ""}, remove=setting)  # 从文件删除并清空运行中的同名配置


def _update_settings(values, runtime, remove=None):  # 更新本机密文文件和内存里的配置
    path = BASE_DIR / "secrets.enc"  # 确定本次要替换的文件
    with settings_lock:  # 让读取、修改和保存按顺序完成
        stored = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}  # 先读原有密文，首次保存时从空表开始
        if not isinstance(stored, dict):  # 最外层必须是按名称取值的对象
            raise ValueError("密钥文件格式错误")  # 格式异常就停下，避免覆盖旧文件
        if remove:  # 这次请求要求删除某一项时
            stored.pop(remove, None)  # 移除对应密文，原本没有也可以继续
        stored.update({key: crypto_util.encrypt(value) for key, value in values.items()})  # 只加密本次传入的值，保留其他项原来的密文
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:  # 在原文件旁建临时目录，保证可以同盘替换
            temp = Path(folder) / path.name  # 临时副本沿用正式文件名
            temp.write_text(json.dumps(stored, indent=2), encoding="utf-8")  # 先把完整内容写到副本里
            temp.replace(path)  # 写完再一次性替换原文件
        # 只有文件成功替换后才切换运行中的配置。
        if remove:  # 刚才删除了配置项时
            _ENC.pop(remove, None)  # 同步清掉内存里的旧值
        _ENC.update(values)  # 把新增和变更的内容放进缓存
        globals().update(runtime)  # 让业务代码随后的读取拿到新设置


def get_secret(name: str, default: str = "") -> str:  # 按名字取一个配置值
    """先读环境变量，再读 DPAPI 密文。"""  # 环境里有值时优先用它
    return os.getenv(name) or _ENC.get(name) or default  # 依次尝试环境变量、本机缓存和默认值


def _require(name: str) -> str:  # 读取启动服务必须具备的配置
    value = get_secret(name)  # 从现有的配置来源中查找
    if not value:  # 空值也按缺失处理
        raise RuntimeError(  # 缺少必要配置就终止启动
            f"缺少 {name}。请先运行 python setup_secrets.py 完成初始化。"  # 指出缺哪一项和可用的初始化命令
        )  # 错误提示中只显示配置名
    return value  # 返回已确认有内容的配置值


# ---------------------------------------------------------------------------
# 数据库
# ---------------------------------------------------------------------------
DB_CONFIG = {  # 准备连接 MySQL 用的各项参数
    "host": os.getenv("DB_HOST", "127.0.0.1"),  # 未指定时连接本机数据库
    "port": int(os.getenv("DB_PORT", "3306")),  # 把端口转成整数，默认用 3306
    "user": os.getenv("DB_USER", "root"),  # 未指定账号时使用 root
    "password": _require("DB_PASSWORD"),  # 数据库密码必须事先配置
    "database": os.getenv("DB_NAME", "ai_agent"),  # 默认连接 ai_agent 库
    "charset": "utf8mb4",  # 使用能存储中文和表情的字符集
    "collation": "utf8mb4_unicode_ci",  # 指定文本比较和排序的规则
}  # 下面的数据库连接会共用这些设置

# ---------------------------------------------------------------------------
# 安全
# ---------------------------------------------------------------------------
FLASK_SECRET_KEY = _require("FLASK_SECRET_KEY")  # Flask 用这项密钥给会话等内容签名

# Ed25519 私钥（PEM）。客户端内置对应公钥，用于校验服务端响应签名。
SIGNING_PRIVATE_KEY_PEM = _require("SIGNING_PRIVATE_KEY")  # 取出服务端签名要用的私钥文本
SIGNING_PUBLIC_KEY_PATH = BASE_DIR / "keys" / "server_public_key.pem"  # 记录客户端验签公钥在服务端的位置

ADMIN_PASSWORD_HASH = _require("ADMIN_PASSWORD_HASH")  # 取管理员密码的哈希值，供登录时核对
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")  # 未指定后台用户名时用 admin

# 令牌有效期（秒）
ACCESS_TOKEN_TTL = int(os.getenv("ACCESS_TOKEN_TTL", str(12 * 3600)))  # 访问令牌默认可以用 12 小时
REFRESH_TOKEN_TTL = int(os.getenv("REFRESH_TOKEN_TTL", str(30 * 86400)))  # 刷新令牌默认可以用 30 天
LOGIN_TICKET_TTL = int(os.getenv("LOGIN_TICKET_TTL", "180"))  # 浏览器登录票据默认留 3 分钟供客户端兑换

# ---------------------------------------------------------------------------
# 站点
# ---------------------------------------------------------------------------
HOST = os.getenv("SERVER_HOST", "0.0.0.0")  # 默认在所有 IPv4 网卡上监听
PORT = int(os.getenv("SERVER_PORT", "47821"))  # 服务端监听端口默认是 47821
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:47821")  # 默认地址指向本机，部署时可指定对外地址

CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "huangyvxinhuang@gmail.com")  # 页面显示的联系邮箱
SITE_NAME = os.getenv("SITE_NAME", "Yvxin Agent")  # 页面和验证邮件里使用的站点名称

# 邮件（SMTP 密码在 secrets.enc，未配置时验证码只在后台可见，由客服转达）
SMTP_HOST = get_secret("SMTP_HOST")  # 发件服务器的地址
SMTP_PORT = int(get_secret("SMTP_PORT", "587"))  # 发件端口按数字读取，默认用 587
SMTP_USER = get_secret("SMTP_USER")  # 登录邮件服务器用的账号
SMTP_FROM_NAME = os.getenv("SMTP_FROM_NAME", SITE_NAME)  # 收件人看到的发件名称，默认用站点名
SMTP_PASSWORD = get_secret("SMTP_PASSWORD")  # 发件时使用的密码或授权码

# 客户端版本要求（强制更新阈值的兜底值，正常情况下以数据库 app_versions 为准）
DEFAULT_MIN_VERSION = os.getenv("DEFAULT_MIN_VERSION", "0.1.0")  # 没有可用版本记录时，用这个最低版本要求

# 卡密线路的上游模型 Key（服务端持有，客户端永远拿不到）。未配置则卡密线路返回 503。
UPSTREAM_BASE_URL = os.getenv("UPSTREAM_BASE_URL", "https://api.deepseek.com/v1")  # 默认把上游请求发到 DeepSeek 的接口
# 兼容既有 DeepSeek 配置。请求只允许按服务端目录中的厂商查找密钥。
PROVIDER_KEYS = {  # 把模型厂商标识对应到各自的密钥配置名
    "deepseek": "UPSTREAM_API_KEY",  # DeepSeek 沿用最初的上游密钥名称
    "openai": "OPENAI_API_KEY",  # OpenAI 单独取自己的密钥
    "gemini": "GEMINI_API_KEY",  # Gemini 使用自己的密钥设置
    "glm": "GLM_API_KEY",  # 智谱模型使用 GLM 这一项
}  # 目前只识别上面这些厂商标识
for _setting in PROVIDER_KEYS.values():  # 遍历已登记的密钥名称
    globals()[_setting] = get_secret(_setting)  # 读到的密钥按配置名保存在模块里


def provider_key(provider):  # 按请求指定的厂商取当前密钥
    return globals()[PROVIDER_KEYS[provider]]  # 先核对厂商，再读取对应的模块变量

# 管理后台固定为本机直连，普通用户登录与版本校验使用公开服务地址。

# 多设备登录违规阶梯：第 3/4/5/6 次累计违规分别封禁
BAN_LADDER_DAYS = [1, 7, 30, 90]  # 封禁时长逐档增加，单位是天
BAN_TRIGGER_COUNT = 3  # 累计到第 3 次违规才开始封禁

# 限流
RATE_LIMIT_DEFAULT = os.getenv("RATE_LIMIT_DEFAULT", "120 per minute")  # 默认每分钟最多 120 次请求

# 高频登录失败后强制验证码
LOGIN_CAPTCHA_AFTER = int(os.getenv("LOGIN_CAPTCHA_AFTER", "5"))  # 失败次数达到门槛后要求额外验证
LOGIN_CAPTCHA_WINDOW_MIN = int(os.getenv("LOGIN_CAPTCHA_WINDOW_MIN", "10"))  # 默认统计最近 10 分钟的失败记录
LOGIN_CAPTCHA_TTL = 600  # 安全验证题保留 600 秒

# 邮箱验证码
EMAIL_CODE_TTL_MIN = int(os.getenv("EMAIL_CODE_TTL_MIN", "10"))  # 邮箱验证码默认 10 分钟内有效
EMAIL_CODE_MAX_ATTEMPTS = int(os.getenv("EMAIL_CODE_MAX_ATTEMPTS", "5"))  # 每个验证码默认最多尝试 5 次
EMAIL_CODE_RESEND_PER_HOUR = int(os.getenv("EMAIL_CODE_RESEND_PER_HOUR", "5"))  # 每小时重发次数默认上限为 5 次

# 密码错误锁定
PASSWORD_FAIL_LIMIT = int(os.getenv("PASSWORD_FAIL_LIMIT", "10"))  # 密码连续输错达到限制后触发锁定
PASSWORD_LOCK_MIN = int(os.getenv("PASSWORD_LOCK_MIN", "60"))  # 默认锁定 60 分钟


def public_key_pem() -> str:  # 读取服务端的验签公钥
    return SIGNING_PUBLIC_KEY_PATH.read_text(encoding="utf-8")  # 按 UTF-8 读出完整的 PEM 文本


def new_secret() -> str:  # 生成一份新的随机密钥
    return secrets.token_hex(32)  # 把 32 个随机字节写成 64 个十六进制字符
