"""响应签名、令牌、密码哈希、CSRF。

所有 /api/v1 响应都包在签名信封里：
    {"v": 1, "payload": "<base64(JSON)>", "sig": "<base64(Ed25519(payload字节))>"}
客户端内置公钥验签，抓包改包会导致验签失败。
"""  # 这里集中处理签名、密码和表单校验

# 安全基础函数：响应签名、令牌校验、密码哈希和 CSRF；不要将哈希值或签名视为明文凭据。

import base64  # 在二进制数据和可保存的文本之间转换
import json  # 把签名原文和令牌内容转成统一格式
import secrets  # 生成难以猜中的随机值
import time  # 计算签发和到期时间
from functools import wraps  # 包装函数时保留原来的名称等信息

import bcrypt  # 生成和核对密码哈希
from cryptography.exceptions import InvalidSignature  # 单独处理签名对不上的情况
from cryptography.hazmat.primitives import serialization  # 读取或导出 PEM 格式的密钥
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # 使用 Ed25519 签名算法

import config  # 读取服务端配置

# ---------------------------------------------------------------------------
# Ed25519
# ---------------------------------------------------------------------------
_PRIVATE_KEY = serialization.load_pem_private_key(  # 启动时从配置读入签名私钥
    config.SIGNING_PRIVATE_KEY_PEM.encode("utf-8"), password=None  # 传入 PEM 字节，密钥本身没有另设口令
)  # 后面签名时复用这把密钥
if not isinstance(_PRIVATE_KEY, Ed25519PrivateKey):  # 确认它确实是 Ed25519 私钥
    raise RuntimeError("SIGNING_PRIVATE_KEY 不是 Ed25519 私钥")  # 类型不对就停止，避免签出客户端读不了的数据


# 签名双方必须使用一致的 JSON 序列化规则。
def _canonical(obj) -> bytes:  # 把要签名的内容变成固定格式的字节
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")  # 固定字段顺序、分隔符和编码，避免同一内容写法不同


def sign_envelope(payload: dict) -> dict:  # 给接口的返回数据签名
    raw = _canonical(payload)  # 先统一原文格式
    sig = _PRIVATE_KEY.sign(raw)  # 用服务端私钥签下这份原文
    return {  # 客户端会同时收到原文和签名
        "v": 1,  # 标明这套响应格式的版本
        "payload": base64.b64encode(raw).decode("ascii"),  # 用 Base64 保留原文的每个字节
        "sig": base64.b64encode(sig).decode("ascii"),  # 签名也转成方便传输的文本
    }  # 客户端可用公钥核对两者


def verify_envelope(envelope: dict) -> dict:  # 检查签过名的响应
    """服务端自检/测试用；客户端实现相同的验签逻辑。"""  # 方便服务端在测试里核对结果
    raw = base64.b64decode(envelope["payload"])  # 还原签名时的原文
    sig = base64.b64decode(envelope["sig"])  # 取出原始签名字节
    _PRIVATE_KEY.public_key().verify(sig, raw)  # 签名对不上时这里会报错
    return json.loads(raw)  # 通过验证后才读业务数据


def sign_bytes(data: bytes) -> str:  # 直接给一段原始数据签名
    return base64.b64encode(_PRIVATE_KEY.sign(data)).decode("ascii")  # 把二进制签名变成可传输的字符串


# ---------------------------------------------------------------------------
# 令牌：base64url(claims).base64url(sig)
# ---------------------------------------------------------------------------
def _b64url(data: bytes) -> str:  # 让二进制数据可以放进令牌
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")  # 选用网址能接受的字符，并去掉末尾的填充


def _b64url_decode(text: str) -> bytes:  # 把令牌中的文本还原为字节
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))  # 补齐编码需要的等号后再解码


def issue_token(account_id: int, device_id: str, token_type: str, ttl: int) -> str:  # 给指定设备签发有时限的登录令牌
    now = int(time.time())  # 用当前秒数作为签发时间
    claims = {  # 写明这张令牌属于谁、能用多久
        "sub": int(account_id),  # 对应的账号编号
        "dev": device_id,  # 绑定的设备
        "typ": token_type,  # 区分访问用和刷新用的令牌
        "jti": secrets.token_hex(16),  # 每张令牌单独编号，方便撤销
        "iat": now,  # 什么时候签发
        "exp": now + ttl,  # 有效期从签发时间开始算
    }  # 这些字段都会一起参与签名
    body = _b64url(_canonical(claims))  # 把令牌正文整理成统一的文本
    sig = _b64url(_PRIVATE_KEY.sign(body.encode("ascii")))  # 对实际要发送的正文签名
    return f"{body}.{sig}"  # 用点隔开正文和签名


class TokenError(Exception):  # 让接口能统一识别令牌问题
    pass  # 调用方按错误类型区分令牌问题


# 校验令牌签名和有效期后才返回载荷。
def verify_token(token: str, expected_type: str | None = None) -> dict:  # 检查令牌的真伪、有效期和用途
    try:  # 先检查外层格式
        body, sig = token.split(".")  # 拆成正文和签名两部分
    except (ValueError, AttributeError):  # 缺少分隔符、多出分隔符或类型不对
        raise TokenError("令牌格式错误")  # 拒绝格式不完整的令牌
    try:  # 还没验证前不能信任正文
        _PRIVATE_KEY.public_key().verify(_b64url_decode(sig), body.encode("ascii"))  # 用配套公钥核对签名
    except (InvalidSignature, ValueError):  # 签名不对或编码有误
        raise TokenError("令牌签名无效")  # 按无效令牌处理
    try:  # 验签通过后再打开正文
        claims = json.loads(_b64url_decode(body))  # 取出账号、设备和有效期等信息
    except (ValueError, json.JSONDecodeError):  # 正文解码或解析失败
        raise TokenError("令牌内容损坏")  # 告知调用方数据不完整
    if int(claims.get("exp", 0)) < int(time.time()):  # 把到期秒数和当前时间比较
        raise TokenError("令牌已过期")  # 过期令牌不能再用
    if expected_type and claims.get("typ") != expected_type:  # 当前接口可能只接受某一种令牌
        raise TokenError("令牌类型不匹配")  # 防止把访问和刷新令牌混用
    return claims  # 把验证后的信息交给接口


# ---------------------------------------------------------------------------
# 密码
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:  # 把密码转成适合入库的哈希
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")  # 每次生成独立的盐，用 bcrypt 计算哈希


def verify_password(password: str, password_hash: str) -> bool:  # 核对输入的密码是否正确
    try:  # 兼容数据库里格式有误的记录
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))  # 按保存的哈希检查这次输入
    except (ValueError, TypeError):  # 密码或哈希格式不符合要求
        return False  # 统一按验证失败处理


# 用户不存在时也跑一次 bcrypt，抹平时间差
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password-for-timing", bcrypt.gensalt(rounds=12)).decode()  # 提前准备一个占位哈希，供账号不存在时使用


def waste_time():  # 让账号不存在时也走一次密码检查
    bcrypt.checkpw(b"wrong", _DUMMY_HASH.encode())  # 减少从响应快慢猜出账号是否存在的机会


# ---------------------------------------------------------------------------
# CSRF
# ---------------------------------------------------------------------------
def new_csrf_token(session) -> str:  # 给当前会话取一个表单校验值
    token = session.get("csrf_token")  # 能复用已有值就不用重新生成
    if not token:  # 当前会话还没生成过校验值
        token = secrets.token_hex(24)  # 随机生成 24 字节后转成十六进制
        session["csrf_token"] = token  # 保存在会话里，提交时再核对
    return token  # 交给页面放进表单


def check_csrf(session, supplied: str | None) -> bool:  # 核对表单是否带了当前会话的校验值
    expected = session.get("csrf_token")  # 从会话里取出正确的值
    return bool(expected and supplied and supplied.isascii() and secrets.compare_digest(expected, supplied))  # 两边都要有内容，先检查字符再比较


# 修改账号状态的网页请求必须通过 CSRF 校验。
def csrf_required(view):  # 给需要防止跨站提交的页面加检查
    from flask import request, session, jsonify, render_template  # 使用 Flask 处理网页和接口请求

    @wraps(view)  # 让 Flask 仍能识别原来的视图名
    def wrapper(*args, **kwargs):  # 先检查请求，再交给原来的页面
        supplied = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")  # 允许从表单或请求头传入校验值
        if not check_csrf(session, supplied):  # 缺少校验值或两边不一致
            if request.path.startswith("/api/"):  # 接口和网页的错误格式不同
                return jsonify(error="CSRF 校验失败，请刷新页面重试"), 403  # 给程序返回 JSON 格式的拒绝原因
            return render_template("error.html", message="页面已过期，请刷新后重试"), 403  # 操作被拒绝，显示错误提示页
        return view(*args, **kwargs)  # 检查通过，交给原来的接口处理

    return wrapper  # 用带检查的函数替换原来的入口
