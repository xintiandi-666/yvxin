"""客户端 API（/api/v1）—— 全部响应使用 Ed25519 签名信封。"""  # 客户端从这组接口登录、查版本和发起对话

# 客户端 API：校验设备与令牌，返回签名信封；模型聊天接口使用流式转发。

import json  # 读取模型目录和厂商返回的用量
import time  # 记录响应时间，控制授权检查间隔
from functools import wraps  # 包装函数时保留原来的名称等信息

import requests  # 发送 HTTP 请求
from flask import Blueprint, Response, g, jsonify, request  # 使用 Flask 处理网页和接口请求

import config  # 读取服务端配置
import db  # 通过数据库模块查询和保存记录
from releases import current_release, version_number  # 查询发布版本和安装包信息
from extensions import allow_account_request, limiter  # 引入请求频率限制
from security import TokenError, sign_envelope, verify_token  # 处理签名和身份校验

bp = Blueprint("api", __name__, url_prefix="/api/v1")  # 给这一版接口统一加上路径前缀

catalog = json.loads((config.BASE_DIR / "models.json").read_text(encoding="utf8"))  # 从服务端自己的清单读取模型信息
MODELS = catalog["models"]  # 可供选择的模型
PROVIDER_BASE_URLS = catalog["provider_urls"]  # 各家模型服务的请求地址
MODEL_ALIASES = {alias: m["id"] for m in MODELS for alias in m.get("aliases", [])}  # 把旧名字和现在的模型编号对应起来


def _request_model(body):  # 从客户端请求里取出模型名称
    model = str(body.get("model", ""))  # 没提供模型时按空字符串处理
    return MODEL_ALIASES.get(model, model)  # 有旧名字就换成新名字



def api_ok(data=None, **extra):  # 按统一格式回复成功结果
    payload = {"ok": True, "data": data, "ts": int(time.time())}  # 带上实际数据和服务器时间
    payload.update(extra)  # 需要时补充额外字段
    return jsonify(sign_envelope(payload))  # 先签名，再作为 JSON 发回


def api_err(code: str, message: str, status: int = 400, **extra):  # 让客户端能按错误代号区分失败原因
    payload = {"ok": False, "code": code, "message": message, "ts": int(time.time())}  # 同时给出用户能看懂的说明
    payload.update(extra)  # 出错时还可以带上封禁期限等信息
    return jsonify(sign_envelope(payload)), status  # 错误消息也签名，并保留 HTTP 状态码


def _bearer() -> str:  # 从请求头里取登录令牌
    header = request.headers.get("Authorization", "")  # 没带身份信息时先用空值
    return header[7:].strip() if header.lower().startswith("bearer ") else ""  # 只认 Bearer 格式，去掉前缀和多余空格


def _session_account(claims):  # 看令牌所属的账号现在还能不能用
    """令牌验签后读取当前账号状态；封禁原因优先于通用的会话失效提示。"""  # 优先把具体受限原因告诉用户
    account = db.get_account(claims["sub"])  # 按签过名的账号编号查数据库
    if not account:  # 没查到这个账号
        return None, api_err("unauthorized", "账号不存在", 401)  # 令牌还在，但账号可能已经注销
    account = db.expire_ban_if_needed(account)  # 封禁时间已到就恢复账号
    ban = db.ban_payload(account)  # 取出封禁原因和解封时间
    if ban:  # 账号还在封禁期内
        return None, api_err("banned", ban["message"], 403, ban=ban)  # 带上封禁详情，方便客户端说明原因
    if account["status"] != "active":  # 账号目前不能正常使用
        return None, api_err("disabled", "账号已被停用，请联系客服", 403)  # 账号停用时不能继续访问接口
    if not db.session_valid(claims["jti"], claims["sub"], claims["dev"]):  # 会话已失效，不能继续使用这个令牌
        return None, api_err("session_revoked", "登录状态已失效，请重新登录", 401)  # 请客户端结束这次已经失效的登录
    return account, None  # 账号可用，第二个位置留给错误信息


# 进入受保护接口前验证令牌、会话和设备关联。
def api_auth(view):  # 给需要登录的接口统一把关
    @wraps(view)  # 让 Flask 仍能识别原来的视图名
    def wrapper(*args, **kwargs):  # 每次请求都先执行这里的检查
        token = _bearer()  # 从请求里拿访问令牌
        if not token:  # 没带令牌
            return api_err("unauthorized", "未登录", 401)  # 缺少身份凭据，先让客户端登录
        try:  # 校验失败要让客户端知道是否需要重新登录
            claims = verify_token(token, "access")  # 这里只接受访问令牌
        except TokenError as exc:  # 令牌到期、类型错误或签名无效
            return api_err("token_invalid", str(exc), 401)  # 带回校验失败的具体原因

        device_id = request.headers.get("X-Device-Id", "")  # 读取这次请求报上来的设备编号
        if claims["dev"] != device_id:  # 检查是不是签发令牌时的那台设备
            return api_err("device_mismatch", "令牌与设备不匹配", 401)  # 拒绝在另一台设备上复用令牌
        account, error = _session_account(claims)  # 再查一次账号和会话有没有失效
        if error:  # 账号或会话已经不能用了
            return error  # 把刚才的错误直接返回

        g.account = account  # 后面的接口可以直接取当前账号
        g.claims = claims  # 退出等操作还需要这张令牌的编号
        return view(*args, **kwargs)  # 检查通过，交给原来的接口处理

    return wrapper  # 用带检查的函数替换原来的入口


# ---------------------------------------------------------------------------
# 登录票据
# ---------------------------------------------------------------------------
def require_release(view):  # 进入登录流程时核对客户端版本
    """旧客户端可能在版本响应前完成自动登录，服务端也检查两种登录入口。"""  # 手动登录和自动登录都得检查
    @wraps(view)  # 让 Flask 仍能识别原来的视图名
    def wrapper(*args, **kwargs):  # 在原接口之前加一道版本检查
        release = current_release()  # 查看服务端正在提供的版本
        if not release:  # 还没有可用的发布记录
            return api_err("release_unavailable", "暂时无法获取发行版本", 503)  # 无法判断客户端是否需要更新，先暂停登录
        installed = version_number(request.headers.get("X-Client-Version"))  # 拆开客户端报来的版本号再比较
        if installed is None or installed < version_number(release["version"]):  # 版本缺失、格式有误或比发行版旧
            return api_err("update_required", f"请先更新到 v{release['version']} 后重新登录", 426)  # 告诉客户端需要升级到哪一版
        return view(*args, **kwargs)  # 检查通过，交给原来的接口处理
    return wrapper  # 用带检查的函数替换原来的入口


@bp.post("/auth/poll")  # 桌面端在这里等浏览器的登录结果
@limiter.limit("120 per minute")  # 每分钟最多 120 次
def auth_poll():  # 桌面端定时来这里查看网页登录进度
    """客户端轮询：网页登录成功后取回一次性票据。

    challenge 是客户端生成的随机串，只有发起登录的客户端知道。
    """  # 随机串用来区分同一台设备的不同登录请求
    body = request.get_json(silent=True) or {}  # 读请求正文，解析失败就用空字典
    device_id = str(body.get("device_id", ""))  # 确认是哪台电脑在等待
    challenge = str(body.get("challenge", ""))  # 取出打开网页时使用的随机串
    if (not 0 < len(device_id) <= 64 or not 0 < len(challenge) <= 128  # 这两个字段都不能为空，也不能过长
            or device_id != request.headers.get("X-Device-Id")):  # 正文和请求头里的设备编号要一致
        return api_err("bad_request", "参数不完整", 400)  # 不符合要求的轮询不会写入登录状态
    ip = request.remote_addr or ""  # 记下轮询请求的来源地址
    ticket = db.find_ticket(device_id, challenge, ip)  # 只找这次登录对应的票据
    if ticket:  # 浏览器已经授权成功
        return api_ok({"ready": True, "ticket": ticket})  # 通知客户端可以拿票据换令牌了
    state = db.login_page_state(device_id, challenge)  # 还没拿到票据，先查网页是否仍开着
    db.desktop_poll(device_id, challenge, ip, finished=state in ("closed", "disconnected"))  # 记录桌面端还在等，页面关闭或断开就结束等待
    return api_ok({"ready": False, "ticket": "", "page_state": state})  # 把网页状态交给客户端决定是否继续轮询


@bp.post("/auth/ticket")  # 接收客户端交回的一次性票据
@limiter.limit("30 per minute")  # 每分钟最多 30 次
@require_release  # 只放行符合版本要求的客户端
def auth_ticket():  # 用刚拿到的一次性票据完成登录
    body = request.get_json(silent=True) or {}  # 读请求正文，解析失败就用空字典
    ticket = str(body.get("ticket", ""))  # 取出待兑换的票据
    device_id = str(body.get("device_id", ""))  # 确认领取票据的设备
    challenge = str(body.get("challenge", ""))  # 核对发起登录时的随机串
    device_name = str(body.get("device_name", ""))[:100]  # 设备名最多保留 100 个字符
    if not ticket or not device_id or not challenge:  # 兑换所需的三项信息缺一不可
        return api_err("bad_request", "参数不完整", 400)  # 信息不齐就不能核对票据归属

    row = db.redeem_ticket(ticket, device_id, challenge)  # 核对票据和设备，成功后标记已使用
    if not row:  # 没找到对应记录
        return api_err("ticket_invalid", "登录票据无效或已过期，请重新登录", 400)  # 过期或用过的票据不能再次兑换

    account = db.get_account(row["account_id"])  # 按票据里的账号编号重新查用户
    if not account:  # 没查到这个账号
        return api_err("unauthorized", "账号不存在", 401)  # 票据签发后账号可能已经注销
    account = db.expire_ban_if_needed(account)  # 封禁时间已到就恢复账号
    ban = db.ban_payload(account)  # 取出封禁原因和解封时间
    if ban:  # 账号还在封禁期内
        return api_err("banned", ban["message"], 403, ban=ban)  # 登录期间被封也要拦住

    if account["status"] != "active":  # 账号目前不能正常使用
        return api_err("disabled", "账号已被停用，请联系客服", 403)  # 账号被停用后不再发新令牌
    license_info = db.license_payload(account["id"])  # 查账号当前有没有可用的卡密
    if license_info["status"] == "active":  # 使用有效卡密时限制同时登录的设备
        if account["active_device_id"] and account["active_device_id"] != device_id:  # 已有另一台设备占用了登录位置
            return api_err("device_conflict", "账号已在其他设备登录", 409)  # 保留原设备的登录状态，拒绝本次换机
        if not account["active_device_id"]:  # 账号还没绑定设备
            db.bind_device(account["id"], device_id, device_name, request.remote_addr or "")  # 把这台设备登记为当前登录设备

    db.upsert_device(account["id"], device_id, device_name)  # 补充新设备或更新老设备的记录
    access = _issue(account["id"], device_id, "access", config.ACCESS_TOKEN_TTL)  # 签发日常请求用的令牌
    refresh = _issue(account["id"], device_id, "refresh", config.REFRESH_TOKEN_TTL)  # 另发一张有效期更长的续期令牌
    return api_ok({  # 把打开主窗口要用的资料一次发回
        "access_token": access,  # 访问令牌
        "refresh_token": refresh,  # 刷新令牌
        "account": _account_payload(account),  # 账号资料
        "license": db.license_payload(account["id"]),  # 卡密状态
        "models": MODELS,  # 可选模型
        "provider_urls": PROVIDER_BASE_URLS,  # 各厂商的接口地址
    })  # 客户端收到后就能恢复会话


def _issue(account_id, device_id, token_type, ttl):  # 发出令牌的同时在数据库登记会话
    from security import issue_token, verify_token as _vt  # 处理签名和身份校验

    token = issue_token(account_id, device_id, token_type, ttl)  # 生成绑定账号和设备的令牌
    claims = _vt(token)  # 读回这张令牌的唯一编号
    db.create_session(claims["jti"], account_id, device_id, token_type, ttl)  # 以后可以单独撤销这次登录
    return token  # 把生成的令牌交给调用方


def _account_payload(account: dict) -> dict:  # 挑出允许客户端查看的账号字段
    return {  # 只发送下面这些信息
        "id": account["id"],  # 编号
        "email": account["email"],  # 邮箱
        "username": account["username"],  # 用户名
        "violation_count": account["violation_count"],  # 违规次数
        "created_at": account["created_at"].strftime("%Y-%m-%d %H:%M:%S"),  # 创建时间
    }  # 密码哈希等内部资料留在服务端


@bp.post("/auth/refresh")  # 登录快到期时从这里换新凭据
@limiter.limit("30 per minute")  # 每分钟最多 30 次
def auth_refresh():  # 用刷新令牌延长登录状态
    token = _bearer()  # 从请求头读取旧凭据
    try:  # 先确认这张令牌仍可用于续期
        claims = verify_token(token, "refresh")  # 访问令牌不能拿来刷新
    except TokenError as exc:  # 旧令牌已经不能用了
        return api_err("token_invalid", str(exc), 401)  # 告诉客户端这次续期为什么失败
    account, error = _session_account(claims)  # 再查一次账号和会话有没有失效
    if error:  # 刷新前还得确认账号能正常使用
        return error  # 把刚才的错误直接返回

    db.revoke_session(claims["jti"])  # 刷新即轮换
    access = _issue(account["id"], claims["dev"], "access", config.ACCESS_TOKEN_TTL)  # 为原设备签发新的访问令牌
    refresh = _issue(account["id"], claims["dev"], "refresh", config.REFRESH_TOKEN_TTL)  # 下次续期改用这张新令牌
    return api_ok({  # 把新凭据和当前账号信息一起发回
        "access_token": access,  # 访问令牌
        "refresh_token": refresh,  # 刷新令牌
        "account": _account_payload(account),  # 账号资料
        "license": db.license_payload(account["id"]),  # 卡密状态
    })  # 客户端据此更新本机登录状态


@bp.get("/auth/status")  # 后台定时检查登录状态用这个地址
def auth_status():  # 在后台确认账号是否仍在线
    """只检查登录状态，不轮换令牌，避免后台检查与前台模型请求竞争。"""  # 检查本身不会用掉刷新令牌
    try:  # 验证传来的登录凭据
        claims = verify_token(_bearer(), "refresh")  # 这里用有效期较长的刷新令牌
    except TokenError as exc:  # 凭据已经过期或有误
        return api_err("token_invalid", str(exc), 401)  # 让客户端按失效原因处理
    if claims["dev"] != request.headers.get("X-Device-Id", ""):  # 核对发起检查的设备身份
        return api_err("device_mismatch", "令牌与设备不匹配", 401)  # 不允许用其他设备的凭据查状态
    account, error = _session_account(claims)  # 再查一次账号和会话有没有失效
    if error:  # 令牌有效也可能已被管理员撤销会话
        return error  # 把刚才的错误直接返回
    if request.args.get("license") == "1":  # 客户端还想一起检查卡密
        return api_ok({"license": db.license_payload(account["id"])})  # 返回最新的授权状态
    return api_ok({})  # 只需知道登录有效时不用附加其他资料


@bp.post("/auth/logout")  # 接收客户端的退出请求
@api_auth  # 先核对登录令牌和设备
def auth_logout():  # 注销当前客户端的登录状态
    db.revoke_session(g.claims["jti"])  # 让当前令牌对应的会话失效
    account = g.account  # 取出刚验证过的账号
    if account["active_device_id"] == g.claims["dev"]:  # 只有正在使用的设备才能解除自己的绑定
        with db.cursor(commit=True) as cur:  # 用同一次数据库操作保存解绑结果
            cur.execute(  # 更新当前账号的绑定信息
                "UPDATE accounts SET active_device_id=NULL, active_device_name=NULL WHERE id=%s",  # 把正在使用的设备编号和名字清空
                (account["id"],),  # 限定到当前账号
            )  # 离开这段操作时提交变更
        db.upsert_device(account["id"], g.claims["dev"], "")  # 同步这台设备的使用记录
    return api_ok({"logged_out": True})  # 通知客户端退出已完成


# ---------------------------------------------------------------------------
# 账号 / 授权 / 模型
# ---------------------------------------------------------------------------
@bp.get("/me")  # 客户端从这里恢复上次登录的账号资料
@api_auth  # 先核对登录令牌和设备
@require_release  # 只放行符合版本要求的客户端
def me():  # 获取当前登录用户的信息
    return api_ok({  # 把账号、授权和当前时间一起发回
        "account": _account_payload(g.account),  # 账号资料
        "license": db.license_payload(g.account["id"]),  # 卡密状态
        "server_time": int(time.time()),  # 服务器时间
    })  # 客户端自动登录时也会用到这些信息


@bp.get("/license")  # 只查授权时不用把账号资料一起取回
@api_auth  # 先核对登录令牌和设备
def license_status():  # 单独查看卡密是否仍然有效
    payload = db.license_payload(g.account["id"])  # 取当前账号绑定的授权信息
    return api_ok(payload)  # 签名后返回给客户端


@bp.post("/account/delete-code")  # 桌面端从这里申请注销验证码
@api_auth  # 先核对请求对应的登录账号
@limiter.limit("3 per minute")  # 限制一分钟内反复请求发信的次数
def send_delete_code():  # 给当前登录账号发送注销专用验证码
    from .web_auth import _send_code  # 复用网页端的发信逻辑
    sent, message = _send_code(g.account["email"], "delete", request.remote_addr or "")  # 只给已登录账号的注册邮箱发注销码
    if not sent:  # 邮件没发出去时不能提示成功
        return api_err("send_failed", message, 400)  # 把失败原因交给客户端显示
    return api_ok({"message": message})  # 告诉用户验证码已经发往注册邮箱


@bp.post("/account/delete")  # 接收账号持有人提交的注销请求
@api_auth  # 身份从登录凭据中取得
@limiter.limit("5 per minute")  # 限制短时间内的注销请求数量
def delete_own_account():  # 核验当前登录凭据和邮箱验证码后注销本人账号
    from .web_auth import _verify_email_code  # 客户端和网页共用邮箱验证码检查
    body = request.get_json(silent=True)  # 读取请求正文，遇到无效 JSON 时交给下方校验
    if (not isinstance(body, dict) or body.get("confirmed") is not True  # 先检查提交的数据和确认标记
            or body.get("confirm_text") not in ("注销", "DELETE")):  # 手动确认语只接受规定的中英文写法
        return api_err("confirmation_required", "请确认删除后果，并手动输入「注销」")  # 缺少任一项确认都不能继续
    code = body.get("code")  # 取出邮箱收到的验证码
    if not isinstance(code, str) or not code:  # 校验验证码的类型和格式
        return api_err("invalid_code", "请输入邮箱验证码")  # 格式不对就先提示重新输入
    # 账号和邮箱只取自已验证的会话。与网页共用注销专用的一次性验证码。
    valid, message = _verify_email_code(g.account["email"], "delete", code)  # 核对当前邮箱下的注销专用验证码
    if not valid:  # 验证码错误、过期或失效时停止处理
        return api_err("invalid_code", message)  # 把校验失败的具体原因返回给用户
    if not db.delete_account(g.account["id"]):  # 只尝试删除当前登录的账号
        return api_err("account_missing", "账户已不存在，请重新登录", 404)  # 账号已经不存在时给出明确提示
    return api_ok({"deleted": True})  # 操作完成后通知客户端清理登录状态


@bp.post("/license/redeem")  # 账号登录后才能提交卡密
@api_auth  # 先核对登录令牌和设备
@limiter.limit("5 per minute")  # 每分钟最多 5 次
def license_redeem():  # 把一张卡密兑换到当前账号
    code = str((request.get_json(silent=True) or {}).get("code", ""))  # 从请求正文读出卡密
    if not allow_account_request("redeem", g.account["id"]):  # 同一个账号也要单独限制兑换次数
        return api_err("rate_limited", "兑换过于频繁，请一分钟后重试", 429)  # 超过账号的兑换次数限制，稍后再试
    result = db.redeem_card(code, g.account["id"])  # 由数据库核对并登记这次兑换
    if not result["ok"]:  # 卡密没能成功兑换
        return api_err("redeem_failed", result["message"], 400)  # 把具体原因交给客户端
    return api_ok({"license": db.license_payload(g.account["id"]), "message": result["message"]})  # 兑换成功后马上返回最新授权


@bp.get("/models")  # 模型选择菜单从这里取最新清单
@api_auth  # 先核对登录令牌和设备
def models():  # 同步客户端可选的模型
    return api_ok({"models": MODELS, "provider_urls": PROVIDER_BASE_URLS})  # 模型和对应服务地址成套返回


@bp.get("/version")  # 客户端打开时会来检查版本
@limiter.limit("60 per minute")  # 每分钟最多 60 次
def version():  # 检查桌面端要不要升级
    current = request.args.get("current", "0.0.0")  # 没带版本时按较早版本处理
    row = current_release()  # 查询当前正式提供的版本
    if not row:  # 没找到对应记录
        return api_err("release_unavailable", "暂时无法获取发行版本", 503)  # 缺少发行记录，无法给客户端提供下载信息
    installed = version_number(current)  # 把本机版本转成可比较的数字
    force = installed is None or installed < version_number(row["version"])  # 旧版或无法判断版本时都要求升级
    return api_ok({  # 把更新需要的信息打包返回
        "version": row["version"],  # 版本号
        "min_version": row["version"],  # 最低版本
        "download_url": request.host_url.rstrip("/") + row["download_url"]  # 下载地址
                        if row["download_url"].startswith("/") else row["download_url"],  # 站内路径补全域名，完整网址直接沿用
        "sha256": row.get("sha256") or "",  # 安装包校验值
        "notes": row.get("notes") or "",  # 版本说明
        "force": force,  # 告诉客户端这次升级是否强制
        "update_available": force,  # 目前发现新版本就要求升级
        "server_time": int(time.time()),  # 服务器时间
    })  # 登录窗口会根据这些字段决定下一步


# 发起模型调用前校验账号授权及可用路线。
@bp.post("/model/preflight")  # 发消息前先确定用卡密还是个人密钥
@api_auth  # 先核对登录令牌和设备
@limiter.limit("60 per minute")  # 每分钟最多 60 次
def model_preflight():  # 在真正发送消息前选择可用的线路
    body = request.get_json(silent=True) or {}  # 读请求正文，解析失败就用空字典
    model = _request_model(body)  # 把别名换成正式模型名
    if model not in {m["id"] for m in MODELS}:  # 只接受服务端清单里的模型
        return api_err("model_unknown", "未知模型", 400)  # 没登记过的模型无法选择线路

    lic = db.license_payload(g.account["id"])  # 查当前账号的卡密状态
    provider = next(m["provider"] for m in MODELS if m["id"] == model)  # 从模型清单查出对应厂商
    route = "card" if lic["status"] == "active" and config.provider_key(provider) else "api_key"  # 卡密有效且服务端有对应厂商密钥时才走卡密
    if route == "api_key" and body.get("has_api_key") is not True:  # 只能用个人密钥，但客户端没准备好
        if lic["status"] == "banned":  # 这张卡已被停用
            return api_err("card_banned", lic["message"], 403, license=lic)  # 如果卡密被停用，优先告诉用户原因
        return api_err("key_required", "该厂商没有可用的卡密线路，请在「模型与密钥」中填写个人 API Key。",  # 引导用户补上个人密钥
                       403, license=lic)  # 同时带上现有卡密状态
    return api_ok({"route": route, "license": lic, "model": model})  # 返回可用线路和确认过的模型


# ---------------------------------------------------------------------------
# 卡密线路代理（SSE 透传；API Key 线路由客户端直连厂商）
# ---------------------------------------------------------------------------
# 检查权限后转发模型请求；流式响应不能按普通 JSON 信封处理。
@bp.post("/chat")  # 接收需要由服务端代发的对话
@api_auth  # 先核对登录令牌和设备
@limiter.limit("30 per minute")  # 每分钟最多 30 次
def chat():  # 卡密有效时，由服务器把对话转发给模型
    body = request.get_json(silent=True) or {}  # 读请求正文，解析失败就用空字典
    model = _request_model(body)  # 把别名换成正式模型名
    messages = body.get("messages")  # 取出要发送的对话
    if not isinstance(messages, list) or not messages:  # 至少要提供一条消息
        return api_err("bad_request", "messages 不能为空", 400)  # 空对话不用再发给厂商
    if model not in {m["id"] for m in MODELS}:  # 只接受服务端清单里的模型
        return api_err("model_unknown", "未知模型", 400)  # 模型不在允许清单里，直接拒绝

    # 不信任预检结果、客户端厂商或网址，每次调用重新读取授权。
    provider = next(m["provider"] for m in MODELS if m["id"] == model)  # 从模型清单查出对应厂商
    lic = db.license_payload(g.account["id"])  # 查当前账号的卡密状态
    if lic["status"] == "banned":  # 这张卡已被停用
        return api_err("card_banned", lic["message"], 403, license=lic)  # 告诉用户卡密被停用的具体原因
    if lic["status"] != "active":  # 其他没有生效的卡密也不能用
        return api_err("card_required", "当前未绑定有效卡密，请使用 API Key 线路", 402)  # 没有有效卡密时需改走个人密钥线路
    key = config.provider_key(provider)  # 从服务器配置找对应厂商的密钥
    if not key:  # 该厂商还没配好
        return api_err("card_not_ready", "卡密线路暂未开通上游通道", 503)  # 服务端还没开通这家厂商的模型

    payload = {  # 只把模型接口需要的字段发过去
        "model": model,  # 模型名称
        "messages": messages,  # 对话历史
        "stream": bool(body.get("stream", True)),  # 是否分段返回回答
    }  # 下面再按需补充工具和采样设置
    if provider != "openai":  # OpenAI 使用默认的采样参数
        payload["temperature"] = 0.4  # 其他厂商的回答随机性调低一些
    if isinstance(body.get("tools"), list):  # 工具清单必须是列表
        if body["tools"] and provider in {"deepseek", "glm"}:  # 这两家厂商带工具时需要特别处理
            payload["thinking"] = {"type": "disabled"}  # 调用工具时关闭思考模式
        payload["tools"] = body["tools"]  # 附上客户端能执行的工具
        payload["tool_choice"] = body.get("tool_choice", "auto")  # 没有指定时让模型自己选工具

    if payload["stream"]:  # 客户端希望边生成边显示
        payload["stream_options"] = {"include_usage": True}  # 请厂商在数据流里附上实际用量

    if not allow_account_request("chat", g.account["id"]):  # 再按账号检查这一分钟发了多少次请求
        return api_err("rate_limited", "模型请求过于频繁，请一分钟后重试", 429)  # 本分钟的聊天次数已用完
    base = config.UPSTREAM_BASE_URL if provider == "deepseek" else PROVIDER_BASE_URLS[provider]  # DeepSeek 地址从配置取，其他厂商查服务端清单
    upstream = f"{base.rstrip('/')}/chat/completions"  # 拼出厂商的对话接口地址
    try:  # 准备连接模型服务
        resp = requests.post(  # 向厂商提交对话
            upstream,  # 只请求服务端选定的地址
            headers={"Authorization": f"Bearer {key}"},  # 用服务器保存的密钥认证
            allow_redirects=False,  # 不跟随跳转，防止凭据被带到别处
            json=payload,  # 只发送前面整理过的字段
            stream=payload["stream"],  # 沿用客户端要求的读取方式
            timeout=(10, 300),  # 连接等 10 秒，读取时最多等 5 分钟
        )  # 如果要求流式回答，正文留到后面逐行读取
    except requests.RequestException:  # 连接失败或网络超时
        db.add_model_log(g.account["id"], "card", model, "upstream_error", ip=request.remote_addr)  # 记录失败的账号、模型和来源
        return api_err("upstream_error", "上游模型连接失败，请稍后重试", 502)  # 让客户端稍后再试，避免误判为登录失败

    if resp.status_code != 200:  # 对方没有返回正常响应
        resp.close()  # 用完及时释放网络连接
        db.add_model_log(g.account["id"], "card", model, f"http_{resp.status_code}",  # 在日志里留下厂商返回的状态码
                         ip=request.remote_addr)  # 附上这次调用的客户端地址
        return api_err("upstream_error", "上游模型返回错误", 502)  # 不把上游的原始错误内容直接发给用户

    claims = g.claims  # 在开始转发前先保存登录信息
    account_id, ip = g.account["id"], request.remote_addr  # 稍后写日志还要用到账号和来源

    def generate():  # 一边接收厂商的回答一边发给客户端
        # 上游可能将 usage 放在独立的最后一帧。断开也只记录一次，不以估算值计费。
        next_check = 0  # 第一段数据到达时马上检查权限
        status = "interrupted"  # 如果中途断开，默认记为未完成
        usage = None  # 有些模型不返回用量
        try:  # 正常结束和中途断开都要记日志
            if not payload["stream"]:  # 客户端要一次拿到完整回答
                usage = _usage(resp.content)  # 直接从完整响应中读取用量
                status = "ok" if usage else "usage_missing"  # 区分正常回答和缺少用量的回答
                yield resp.content  # 把原始内容一次发完
                return  # 不再按行处理
            for line in resp.iter_lines(chunk_size=None):  # 流式回答按原先的行逐段读取
                if time.monotonic() >= next_check:  # 检查权限的时间到了
                    if not db.session_valid(claims["jti"], claims["sub"], claims["dev"]):  # 会话已失效，不能继续使用这个令牌
                        status = "revoked"  # 记录会话已被撤销
                        return  # 立即停止发送回答
                    current = db.license_payload(account_id)  # 生成回答期间卡密也可能失效
                    if current["status"] != "active":  # 发现卡密已不能使用
                        status = "card_revoked"  # 单独记录因卡密失效而停止
                        error = {"error": {"message": current.get("message") or "卡密已失效"}}  # 尽量带上具体失效原因
                        yield b"data: " + json.dumps(error).encode() + b"\n\n"  # 按客户端认识的分段格式发送错误
                        return  # 后面的内容不再转发
                    next_check = time.monotonic() + 5  # 至少隔五秒再查一次，减少数据库访问
                if line.startswith(b"data:"):  # 只解析带实际数据的行
                    data = line[5:].strip()  # 去掉开头的标记和两边的空格
                    if data == b"[DONE]":  # 厂商明确表示回答已经发完
                        status = "ok" if usage else "usage_missing"  # 根据是否收到用量区分完成状态
                    else:  # 普通数据里也可能带用量
                        usage = _usage(data) or usage  # 有新统计就更新，否则保留上一次的
                yield line + b"\n"  # 补回读行时去掉的换行再发送
        finally:  # 即使客户端断开，也要释放连接并记录用量
            resp.close()  # 用完及时释放网络连接
            prompt, completion = usage or (0, 0)  # 没拿到实际用量时两项都记零
            db.add_model_log(account_id, "card", model, status, prompt, completion, ip=ip)  # 一次请求只写一条最终记录

    return Response(generate(), mimetype="text/event-stream" if payload["stream"] else "application/json",  # 按请求方式选择事件流或普通 JSON
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})  # 请代理及时转发，避免攒完一整段才显示


def _usage(data):  # 提取厂商实际报告的输入和输出用量
    try:  # 并非每一段数据都有统计信息
        counts = json.loads(data)["usage"]  # 先找到用量字段
        values = counts["prompt_tokens"], counts["completion_tokens"]  # 分别取提问和回答消耗的词元数
        if all(type(n) is int and 0 <= n <= 2147483647 for n in values):  # 两项都得是数据库能存下的非负整数
            return values  # 返回核对后的两项计数
    except (ValueError, KeyError, TypeError):  # 格式不对或字段不全就忽略
        pass  # 缺少统计不影响正常转发回答
    return None  # 没有可靠数据就不估算


@bp.get("/health")  # 客户端从这里检查服务是否可用
def health():  # 供客户端检查网络和服务状态
    return api_ok({"status": "ok", "server_time": int(time.time())})  # 返回带签名的在线状态和服务器时间
