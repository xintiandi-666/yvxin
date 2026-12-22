"""网页登录 / 注册（邮箱验证码）/ 账号页。

客户端登录流程：
  客户端生成 device_id + challenge
  → 打开 /login?device_id=..&challenge=..
  → 用户密码登录或邮箱验证码登录
  → 服务端签发一次性 ticket，跳转 /login/success
  → 客户端凭 ticket + challenge 换取令牌
"""  # 登录流程说明结束

# 网页账号流程：保留 device_id、challenge、state 等回跳参数，将浏览器登录结果交给客户端兑换。

import random  # 给登录安全验证随机出一道算术题
import logging  # 使用 Python 的日志工具
import re  # 检查邮箱、验证码和页面编号的格式
import secrets  # 生成随机会话编号并比对验证码
import time  # 检查验证题时效，必要时短暂等待客户端
from datetime import datetime  # 判断验证码、注册申请和临时锁定是否到期

from flask import abort, current_app, Blueprint, redirect, render_template, request, session, url_for  # 处理页面路由、浏览器会话、表单和跳转

import config  # 读取站点信息、验证码期限和登录限制
import db  # 访问账号、登录、卡密和设备记录
import mailer  # 检查发件设置并发送验证码
import security  # 校验表单令牌和账号密码
from extensions import allow_account_request, limiter  # 限制接口访问频率和单个账号的操作次数

bp = Blueprint(  # 把网页账号功能归在同一个 Flask 蓝图里
    "web_auth", __name__,  # 其他页面通过 web_auth 查找这些路由
    template_folder=str(config.ROOT_DIR / "web-auth" / "templates"),  # 账号相关的网页模板放在这里
    static_folder=str(config.ROOT_DIR / "web-auth" / "static"),  # 页面所用样式和脚本从此目录读取
    static_url_path="/auth-static",  # 账号页资源统一从这个网址前缀访问
)  # 网页账号路由配置完成

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")  # 预先编译邮箱格式规则，登录和注册时都能用


# ---------------------------------------------------------------------------
# 通用
# ---------------------------------------------------------------------------
def _template_ctx(**kw):  # 整理账号页共用的模板参数
    ctx = {  # 先填各页都有的资料
        "site_name": config.SITE_NAME,  # 页面上显示的站点名称
        "contact_email": config.CONTACT_EMAIL,  # 遇到问题时可联系的邮箱
        "csrf_token": security.new_csrf_token(session),  # 让表单提交时带回会话专用的防伪令牌
        "mail_configured": mailer.configured(),  # 告诉页面能否直接通过邮件发码
        "code_ttl_min": config.EMAIL_CODE_TTL_MIN,  # 页面上显示的验证码有效分钟数
    }  # 公共字段准备完成
    ctx.update(kw)  # 再合入当前页面独有的数据
    return ctx  # 把整理好的字段交给模板


# 限制外部参数长度；登录方式切换和注册页面都要保留这些参数。
def _device_params():  # 从网址或表单里取出桌面端发来的授权参数
    return {  # 每项都去掉首尾空白并限制长度
        "device_id": request.values.get("device_id", "").strip()[:64],  # 设备编号最多保留 64 个字符
        "challenge": request.values.get("challenge", "").strip()[:128],  # 本次登录的验证参数最多 128 个字符
        "state": request.values.get("state", "").strip()[:64],  # 保留客户端附带的状态值，最多 64 个字符
        "device_name": request.values.get("device_name", "").strip()[:100],  # 设备显示名最多 100 个字符
    }  # 这组参数会在各登录步骤间传递


def _mask_email(email: str) -> str:  # 展示收件地址时遮住邮箱名的一部分
    name, _, domain = email.partition("@")  # 按第一个 @ 拆开邮箱名和域名
    if len(name) <= 2:  # 邮箱名只有一两个字符时
        masked = name[:1] + "***"  # 只露出第一个字符
    else:  # 较长的邮箱名保留更多辨认线索
        masked = name[:2] + "***" + name[-1:]  # 显示前两位和最后一位，中间用星号隔开
    return f"{masked}@{domain}"  # 拼回完整域名，方便用户核对收件箱


def _captcha_required(ip: str, email: str = "") -> bool:  # 按近期登录失败次数判断是否要加一道算术题
    limit = config.LOGIN_CAPTCHA_AFTER  # 单个邮箱触发额外验证的失败次数
    window = config.LOGIN_CAPTCHA_WINDOW_MIN  # 只统计配置指定的最近几分钟
    if email and db.login_failures(ip, email, window) >= limit:  # 检查该地址对这个邮箱的失败次数是否达到门槛
        return True  # 这个账号需要完成安全验证
    return db.login_failures(ip, "", window) >= limit * 2  # 同一地址的累计失败次数达到双倍门槛也要验证


def _new_captcha() -> str:  # 准备一道简单加法题
    a, b = random.randint(2, 9), random.randint(2, 9)  # 两个加数分别从二到九随机选择
    session["captcha_answer"] = str(a + b)  # 把正确答案以文字形式保存到会话中
    session["captcha_at"] = time.time()  # 记住出题时间，稍后检查是否过期
    return f"{a} + {b} = ?"  # 页面只拿到题目


def _captcha_ok(supplied: str) -> bool:  # 检查这次提交的算术题答案
    answer = session.pop("captcha_answer", None)  # 取出后立即移除答案，同一道题只核对一次
    issued = session.pop("captcha_at", 0)  # 同时取出出题时间
    if not answer or not supplied:  # 没有出过题或没填答案时
        return False  # 本次验证不通过
    try:  # 尝试从出题时间算出已经过了多久
        if time.time() - float(issued) > config.LOGIN_CAPTCHA_TTL:  # 比较答题用时和允许的时长
            return False  # 题目已经过期
    except (TypeError, ValueError):  # 出题时间缺失或格式错误时
        return False  # 按无效题目处理
    return secrets.compare_digest(str(answer), str(supplied).strip())  # 去掉输入两侧空白后与正确答案比对


# 校验验证码有效性、用途及尝试次数，避免不同操作间复用。
def _verify_email_code(email: str, purpose: str, supplied: str) -> tuple[bool, str]:  # 核对指定用途的邮箱验证码，返回是否通过和提示文字
    row = db.get_email_code(email, purpose)  # 只取这个邮箱、这个用途下最新的未用验证码
    if not row or row["expires_at"] < datetime.now():  # 先检查记录是否存在以及是否过期
        return False, "验证码已过期，请重新获取"  # 提示用户重新取码
    if row["attempts"] >= config.EMAIL_CODE_MAX_ATTEMPTS:  # 核对允许尝试的次数是否已经用完
        db.mark_email_code_used(row["id"])  # 达到上限的验证码直接作废
        return False, "验证码尝试次数过多，请重新获取"  # 告诉用户这条验证码不能再试
    if not re.fullmatch(r"[0-9]{6}", supplied) or not secrets.compare_digest(row["code"], supplied):  # 必须是六个数字，内容也要与记录一致
        attempts = db.bump_email_code_attempts(row["id"])  # 填错一次就增加一次失败计数
        left = config.EMAIL_CODE_MAX_ATTEMPTS - attempts  # 从总额度里减掉已尝试次数
        return False, f"验证码错误，还可尝试 {max(0, left)} 次"  # 提示还能试几次，最少显示零次
    if not db.consume_email_code(row["id"]):  # 内容正确后还要由数据库再次检查并核销
        return False, "验证码已失效，请重新获取"  # 如果已经过期或被其他请求用掉就重新取码
    return True, ""  # 验证通过，无需另附错误说明


def _send_code(email: str, purpose: str, ip: str) -> tuple[bool, str]:  # 生成验证码并把发信结果整理成页面提示
    if purpose == "delete" and not mailer.configured():  # 注销操作必须能给本人邮箱发送验证码
        return False, "邮件服务尚未配置，暂时无法发送注销验证码。"  # 未配置邮件服务时直接说明无法发信
    issued = db.issue_email_code(email, purpose, ip, config.EMAIL_CODE_TTL_MIN)  # 按当前用途、来源地址和有效期申请验证码
    if not issued:  # 数据库这次没有签发验证码时
        return False, "验证码发送次数已达每小时上限，请稍后再试。"  # 页面提示稍后再尝试
    code_id, code = issued  # 分别拿到记录编号和用于发信的六位数字
    if not mailer.configured():  # 检查服务端有没有绑定发件邮箱
        return False, "尚未绑定发件邮箱，验证码已生成，请联系管理员获取。"  # 没有发件服务时提示联系管理员取码
    sent, detail = mailer.send_code(email, code, purpose)  # 按验证码用途发送对应的邮件
    if sent:  # 发件服务器接受邮件后
        return True, (f"发件服务器已接受验证码邮件，收件地址为 {_mask_email(email)}。"  # 提示发往哪个邮箱，地址只显示一部分
                      f"验证码 {config.EMAIL_CODE_TTL_MIN} 分钟内有效。若未收到，请检查垃圾邮件和邮箱地址。")  # 补上有效期和找不到邮件时的检查办法
    db.mark_email_code_used(code_id)  # 正式发信失败后作废这条验证码
    return False, detail  # 把发信失败的具体说明交给页面


# ---------------------------------------------------------------------------
# 登录
# ---------------------------------------------------------------------------
@bp.before_request  # 处理本组路由前先检查客户端是否还在等待
def require_desktop_login():  # 限制登录和注册页的访问时机
    """只为正在等待授权的客户端显示登录和注册表单。"""  # 只有有效的桌面登录流程才能进入表单
    if request.endpoint == "web_auth.login_success":  # 登录成功页单独检查一次性标记
        if not session.pop("show_login_success", False):  # 取出并清除刚才登录成功时留下的标记
            abort(404)  # 没有标记就不能直接打开成功页
        return  # 通过检查后继续显示成功页
    if not request.path.startswith(("/login", "/register")):  # 其他账号页面不用经过桌面等待检查
        return  # 交给原来的页面逻辑处理
    params = _device_params()  # 读取当前请求带来的设备资料
    device, challenge = params["device_id"], params["challenge"]  # 取出定位这次登录需要的两个参数
    if device and challenge:  # 设备编号和验证参数都要有
        ip = request.remote_addr or ""  # 同时核对发起连接的地址
        waiting = db.desktop_waiting(device, challenge, ip)  # 查客户端是否还在轮询这次登录
        # 客户端先打开浏览器再启动轮询，首次导航可能比首个轮询早到。
        if waiting is None and request.endpoint == "web_auth.login_page":  # 首次打开登录页可能比客户端第一次轮询还快
            for delay in (0.1, 0.25, 0.5, 1.0):  # 用逐渐变长的间隔重查四次
                time.sleep(delay)  # 稍等客户端写入等待状态
                waiting = db.desktop_waiting(device, challenge, ip)  # 用同样的设备、验证参数和地址重查
                if waiting is not None:  # 只要查到明确结果就不必再等
                    break  # 提前结束重试
        if waiting:  # 只有仍在等待授权的客户端才放行
            return  # 继续处理登录或注册页面
    abort(404)  # 其余情况隐藏登录入口


@bp.post("/login/page-status")  # 接收登录页面的状态上报
@limiter.limit("120 per minute")  # 每分钟最多接收一百二十次上报
@security.csrf_required  # 校验浏览器会话的防伪令牌
def login_page_status():  # 处理登录页打开、心跳和关闭事件
    """网页只上报当前文档是否还在；账号授权仍由原有登录流程签发票据。"""  # 上报页面是否还在不会签发登录凭据
    device_id = request.form.get("device_id", "")  # 读取关联的桌面设备编号
    challenge = request.form.get("challenge", "")  # 取出本次登录的验证参数
    page_id = request.form.get("page_id", "")  # 区分同一次登录打开的多个页面
    event = request.form.get("event", "")  # 读取这次上报的事件名
    if not (0 < len(device_id) <= 64 and 0 < len(challenge) <= 128  # 检查设备编号和验证参数非空且长度合规
            and re.fullmatch(r"[0-9a-f]{32}", page_id) and event in {"open", "ping", "close"}):  # 页面编号须为三十二位小写十六进制，事件只能是三种之一
        return "", 400  # 格式不对时返回参数错误，不附正文
    db.report_login_page(device_id, challenge, page_id, event)  # 将这次页面活动保存到数据库
    return "", 204  # 上报成功，不需要返回内容


@bp.get("/login")  # 浏览器打开登录页的入口
def login_page():  # 准备登录表单需要的资料
    ctx = _template_ctx(**_device_params())  # 把设备参数和页面公共信息放在一起
    ctx["code_mode"] = request.args.get("mode") == "code"  # 按网址参数决定是否直接展示验证码登录
    ctx["email"] = request.args.get("email", "")  # 有已填的邮箱就回填
    ctx["notice"] = request.args.get("notice", "")  # 读取跳转时附带的提示文字
    ip = request.remote_addr or ""  # 取请求地址供失败次数检查
    if not ctx["code_mode"] and _captcha_required(ip):  # 密码登录且近期失败频繁时才需要额外验证
        ctx["captcha_question"] = _new_captcha()  # 为这次表单生成新的加法题
    return render_template("login.html", **ctx)  # 按选中的登录方式展示页面


@bp.post("/login")  # 接收登录表单
@limiter.limit("20 per minute")  # 每分钟最多提交二十次
def login_submit():  # 分别处理密码登录和验证码登录
    params = _device_params()  # 保存客户端授权所需的参数
    ctx = _template_ctx(**params)  # 即使验证失败，重画页面时也要保留这些参数
    if not security.check_csrf(session, request.form.get("csrf_token")):  # 先核对表单令牌是否属于当前会话
        ctx["error"] = "页面已过期，请刷新后重试"  # 提示页面已经失效
        return render_template("login.html", **ctx), 403  # 重新显示登录页并拒绝本次提交

    email = request.form.get("email", "").strip().lower()  # 去掉邮箱首尾空白并转为小写
    mode = request.form.get("mode", "password")  # 未指定登录方式时默认按密码处理
    ip = request.remote_addr or ""  # 记下来源地址，用于检查登录频率
    if not EMAIL_RE.match(email):  # 先检查邮箱格式
        ctx["error"] = "请输入有效的邮箱"  # 给出邮箱填写要求
        return render_template("login.html", **ctx), 400  # 返回登录页让用户更正

    # ---- 邮箱验证码登录 ----
    if mode == "code":  # 选择验证码登录时先核对邮件里的六位数字
        supplied = request.form.get("code", "").strip()  # 读取验证码并去掉粘贴时带入的空白
        ok, message = _verify_email_code(email, "login", supplied)  # 只接受为登录签发的验证码
        if not ok:  # 验证未通过时保留当前表单
            ctx["error"] = message  # 显示失败原因和剩余次数等信息
            ctx["code_mode"] = True  # 保持验证码登录模式
            ctx["email"] = email  # 保留已经填写的邮箱
            return render_template("login.html", **ctx), 401  # 重新展示表单并返回未通过身份验证的状态
        account = db.get_account_by_email(email)  # 验证码通过后再按邮箱查询账号
        if not account:  # 发码后账号可能已不存在
            ctx["error"] = "邮箱或验证码错误"  # 统一提示邮箱或验证码错误
            ctx["code_mode"] = True  # 用户仍停留在验证码表单
            ctx["email"] = email  # 保留邮箱，便于用户核对
            return render_template("login.html", **ctx), 401  # 账号不存在就不进入后续授权
        return _finish_login(account, params, ctx, ip)  # 继续检查账号、设备并签发登录票据

    # ---- 密码登录 ----
    password = request.form.get("password", "")  # 按原样读取密码，保留首尾空格
    if not password:  # 检查是否漏填密码
        ctx["error"] = "请输入密码"  # 提醒用户补上密码
        return render_template("login.html", **ctx), 400  # 缺少必填字段时重新展示表单

    if _captcha_required(ip, email):  # 根据地址和邮箱决定是否要核对加法题
        if not _captcha_ok(request.form.get("captcha", "")):  # 验证提交的答案和题目有效期
            ctx["error"] = "登录尝试过于频繁，请完成验证码后重试"  # 提示需要先完成安全验证
            ctx["captcha_question"] = _new_captcha()  # 重新出题，原题已经用过
            ctx["email"] = email  # 保留邮箱，免得再次填写
            db.record_login_attempt(ip, email, False)  # 将本次失败计入登录限制
            return render_template("login.html", **ctx), 429  # 重新展示题目，并提示请求过于频繁

    account = db.get_account_by_email(email)  # 通过小写邮箱查找登录账号
    if not account:  # 没找到账号时也走失败流程
        security.waste_time()  # 减少账号存在与否造成的响应时间差
        db.record_login_attempt(ip, email, False)  # 记录这个来源对该邮箱的失败尝试
        ctx["error"] = "邮箱或密码错误"  # 使用和密码错误相同的提示
        return render_template("login.html", **ctx), 401  # 返回身份验证失败的登录页

    locked_until = account.get("locked_until")  # 读取连续输错密码触发的临时锁定期限
    if locked_until and locked_until > datetime.now():  # 锁定时间尚未结束就不继续检查密码
        ctx["error"] = (  # 准备锁定提示
            f"密码错误次数过多，账号已临时锁定至 "  # 说明临时锁定的原因
            f"{locked_until.strftime('%Y-%m-%d %H:%M')}，也可使用邮箱验证码登录。"  # 列出解锁时刻和可用的邮箱验证码方式
        )  # 锁定说明拼接完成
        ctx["code_mode"] = False  # 保持密码表单，用户可手动切换
        ctx["email"] = email  # 保留邮箱，方便切换验证方式
        return render_template("login.html", **ctx), 423  # 用 423 状态告知账号仍处于锁定中

    if not security.verify_password(password, account["password_hash"]):  # 将输入密码与数据库里的密码哈希核对
        db.record_login_attempt(ip, email, False)  # 先把失败计入地址和邮箱的尝试记录
        attempts, until = db.record_password_failure(  # 另外累加账号自身的密码错误次数
            account["id"], config.PASSWORD_FAIL_LIMIT, config.PASSWORD_LOCK_MIN)  # 用配置里的次数门槛和锁定时长判断是否锁定
        if until:  # 这次输错刚好触发锁定时
            ctx["error"] = (  # 拼出新的锁定提示
                f"密码错误次数过多，账号已锁定至 {until.strftime('%Y-%m-%d %H:%M')}，"  # 展示具体解锁时间
                "可稍后重试或使用邮箱验证码登录。"  # 提醒用户稍后再试或切换到邮箱验证码
            )  # 提示文字结束
            return render_template("login.html", **ctx), 423  # 以锁定状态重新展示登录页
        ctx["error"] = f"邮箱或密码错误（连续错误 {attempts} 次，"  # 未锁定时提示密码已连续输错几次
        ctx["error"] += f"{config.PASSWORD_FAIL_LIMIT} 次后临时锁定）"  # 同时告诉用户输错多少次会临时锁定
        return render_template("login.html", **ctx), 401  # 返回登录页允许下一次尝试

    # 只有密码校验通过才展示封禁原因，匿名请求不泄露账号状态。
    account = db.expire_ban_if_needed(account)  # 密码正确后检查账号封禁有没有到期
    if account["status"] != "active":  # 还不能正常使用的账号不继续发码
        ban = db.ban_payload(account)  # 取出可能存在的封禁信息
        ctx.update(ban=ban, error=ban["message"] if ban else "账号已停用")  # 有封禁就显示详情，其他情况提示停用
        return render_template("login.html", **ctx), 403  # 拒绝本次登录并展示账号状态

    # 密码通过只触发邮件验证。两条登录路径均在验证码消费成功后才签发票据。
    db.clear_password_failures(account["id"])  # 密码已经验证通过，清掉先前的密码错误计数
    ctx.update(code_mode=True, email=email)  # 切换到验证码输入页并带上邮箱
    sent, message = _send_code(email, "login", ip)  # 向账号邮箱发送登录验证码
    ctx["notice" if sent else "error"] = message  # 根据是否发出选择普通提示或错误提示
    return render_template("login.html", **ctx)  # 展示输入验证码的下一步


# 统一完成网页登录，并处理客户端授权票据流程。
def _finish_login(account: dict, params: dict, ctx: dict, ip: str):  # 验证成功后检查账号和设备，最后给客户端发放票据
    db.clear_login_attempts(ip, account["email"])  # 清理该地址和邮箱先前的登录尝试
    account = db.expire_ban_if_needed(account)  # 重新检查是否已达到解封时间
    ban = db.ban_payload(account)  # 读取仍然有效的封禁说明
    if ban:  # 账号还在封禁中时不能继续
        ctx["ban"] = ban  # 把期限、理由等详情交给页面
        ctx["error"] = ban["message"]  # 同时准备可直接展示的文字
        return render_template("login.html", **ctx), 403  # 返回封禁提示并拒绝授权

    if account["status"] != "active":  # 再检查账号是否因其他原因停用
        ctx["error"] = "账号已停用"  # 明确提示账号状态
        return render_template("login.html", **ctx), 403  # 停用账号不签发票据

    # 仅持有有效卡密的账号受单设备限制；API Key 线路不限制设备
    license_active = db.license_payload(account["id"])["status"] == "active"  # 查询当前是否有有效的卡密授权
    if license_active:  # 有效授权需要核对绑定设备
        bound = account["active_device_id"]  # 取出账号当前绑定的设备编号
        if bound and bound != params["device_id"]:  # 已有绑定且这次来自另一台设备时
            count, _days, _until = db.record_violation(account["id"])  # 累计一次违规，并按次数判断是否自动封禁
            account = db.get_account(account["id"])  # 重新读取可能刚被封禁的账号
            ban = db.ban_payload(account)  # 检查这次违规有没有触发封禁
            if ban:  # 如果已触发封禁
                ctx["ban"] = ban  # 把新的封禁信息交给登录页
                ctx["error"] = ban["message"]  # 说明封禁原因和期限
                return render_template("login.html", **ctx), 403  # 以禁止访问状态返回登录页
            remaining = max(1, 3 - count)  # 按三次门槛估算还差几次，提示最少显示一次
            ctx["error"] = (  # 尚未封禁时提示设备冲突
                "该账号已在其他设备登录。单账号仅允许一台设备在线。"  # 说明一个账号只允许一台设备在线
                f"这是第 {count} 次违规，再违规 {remaining} 次将被临时封禁。"  # 给出已有违规次数和剩余次数
                f"如确需更换设备，请先在原设备退出，或联系客服 {ctx['contact_email']}。"  # 提醒换机前退出或联系客户服务人员
            )  # 换机处理提示结束
            return render_template("login.html", **ctx), 409  # 以冲突状态返回登录页

        if not bound:  # 还没有绑定设备时才建立新绑定
            db.bind_device(account["id"], params["device_id"],  # 把当前登录的设备绑定到此账号
                           params["device_name"] or "Windows 客户端", ip)  # 设备没给名称就用 Windows 客户端，同时记录地址

    ticket = db.create_ticket(account["id"], params["device_id"],  # 请求数据库为当前账号和设备签发票据
                              params["challenge"], ip)  # 还要带上这次登录的验证参数和来源地址
    if not ticket:  # 客户端等待已失效等情况可能无法签发
        return render_template("error.html", message="登录请求已过期，请返回桌面应用重新登录。"), 403  # 把登录失败的原因交给统一的错误页面显示
    # 只更新用户态，保留后台管理员的登录标记
    _start_web_session(account["id"])  # 同步建立浏览器端的账号会话
    security.new_csrf_token(session)  # 为后续网页操作准备防伪令牌
    db.add_admin_log("system", "ticket_issued", account["email"],  # 将成功签发票据的事件记入日志
                     f"device={params['device_id']}", ip, account_id=account["id"])  # 日志保留设备编号、来源地址和账号编号
    session["show_login_success"] = True  # 只允许紧接着打开一次登录成功页
    return redirect(url_for("web_auth.login_success"))  # 跳到提示用户返回应用的页面


@bp.post("/login/send-code")  # 单独处理发送或重发登录验证码
@limiter.limit("6 per hour")  # 每小时最多请求六次
def login_send_code():  # 不经过密码表单也可以申请登录验证码
    params = _device_params()  # 取出本次客户端授权信息
    ctx = _template_ctx(**params, code_mode=True)  # 发码后仍然显示验证码表单
    if not security.check_csrf(session, request.form.get("csrf_token")):  # 核对发码表单的防伪令牌
        ctx["error"] = "页面已过期，请刷新后重试"  # 提示用户刷新失效的页面
        return render_template("login.html", **ctx), 403  # 令牌无效时拒绝发码
    email = request.form.get("email", "").strip().lower()  # 把收件地址整理成统一的小写形式
    if not EMAIL_RE.match(email):  # 检查邮箱格式是否有效
        ctx["error"] = "请输入有效的邮箱"  # 提示更正收件地址
        return render_template("login.html", **ctx), 400  # 格式不合要求时回到登录页
    ctx["email"] = email  # 发码结束后保留收件邮箱

    # 保持公开回复一致，同时说明注册未完成时应走的流程。
    notice = ("只有完成注册的邮箱才会收到登录验证码。若你还在注册，请先返回注册页完成邮箱验证。"  # 用统一提示说明未完成注册时应该怎么做
              "已注册用户请检查收件箱和垃圾邮件。")  # 同时提醒已注册用户查看垃圾邮件
    account = db.get_account_by_email(email)  # 查找收件邮箱对应的账号
    if not account or db.expire_ban_if_needed(account)["status"] != "active":  # 账号不存在或解封检查后仍未启用时
        ctx["notice"] = notice  # 也使用通用提示，避免泄露账号状态
        return render_template("login.html", **ctx)  # 显示提示但不发送邮件
    if db.login_failures(request.remote_addr or "", email, 60) > 10:  # 检查同一地址和邮箱一小时内的失败次数是否超过十次
        ctx["error"] = "请求过于频繁，请稍后再试"  # 提示稍后再试
        return render_template("login.html", **ctx), 429  # 失败次数过多时暂时限制发码
    sent, message = _send_code(email, "login", request.remote_addr or "")  # 为正常账号发送登录验证码
    ctx["notice" if sent else "error"] = notice if sent else message  # 发出后沿用通用说明，失败时显示具体原因
    return render_template("login.html", **ctx)  # 展示发码结果和验证码输入框


@bp.get("/login/success")  # 客户端授权后的成功页地址
def login_success():  # 展示网页登录完成的提示
    return render_template("login_success.html")  # 返回带有倒计时关页功能的模板


# ---------------------------------------------------------------------------
# 注册（邮箱验证码）
# ---------------------------------------------------------------------------
@bp.route("/register", methods=["GET", "POST"])  # 打开注册页和提交资料共用这个地址
@limiter.limit("6 per hour", methods=["POST"])  # 每小时最多提交六次注册资料
def register():  # 收集账号信息，先验证邮箱再正式建号
    ctx = _template_ctx(**_device_params())  # 注册过程中继续带上桌面端的登录参数
    if request.method == "GET":  # 首次打开页面时不写数据库
        return render_template("register.html", **ctx)  # 展示空白注册表单

    if not security.check_csrf(session, request.form.get("csrf_token")):  # 提交资料时先核对表单令牌
        ctx["error"] = "页面已过期，请刷新后重试"  # 提醒刷新失效的注册页
        return render_template("register.html", **ctx), 403  # 拒绝无效提交并重新展示表单
    email = request.form.get("email", "").strip().lower()  # 把注册邮箱统一为小写
    password = request.form.get("password", "")  # 保留密码的原始内容
    username = request.form.get("username", "").strip()[:50]  # 昵称去掉首尾空白，最多保留五十个字符
    if not EMAIL_RE.match(email):  # 先确认邮箱写法正确
        ctx["error"] = "邮箱格式不正确"  # 指出邮箱格式有误
        return render_template("register.html", **ctx), 400  # 回到注册页修正邮箱
    if len(password) < 8:  # 检查密码是否达到最低长度
        ctx["error"] = "密码至少 8 位"  # 提示至少八个字符
        return render_template("register.html", **ctx), 400  # 密码太短时仍停留在注册页
    if db.get_account_by_email(email):  # 检查是否已有账号使用这个邮箱
        ctx["error"] = "该邮箱已注册，请直接登录"  # 提醒已有用户直接登录
        return render_template("register.html", **ctx), 409  # 返回邮箱占用的冲突状态

    db.create_pending_registration(email, username, security.hash_password(password))  # 暂存邮箱、昵称和密码哈希，等待收件人验证
    return _registration_code(ctx, email)  # 申请注册专用验证码并打开验证页


def _registration_code(ctx, email):  # 首次发送和重新发送注册验证码共用这段处理
    sent, message = _send_code(email, "register", request.remote_addr or "")  # 按注册用途发码，记录请求来源
    ctx.update(email=email, masked_email=_mask_email(email))  # 表单保留原邮箱，展示时只露出部分字符
    ctx["notice" if sent else "error"] = message  # 发出时显示收件提示，失败时显示原因
    return render_template("verify_register.html", **ctx)  # 停留在注册验证页等待输入


@bp.post("/register/resend")  # 接收重新发送注册验证码的请求
@limiter.limit("6 per hour")  # 每小时最多请求重发六次
def register_resend():  # 检查原注册资料仍有效后再重发
    ctx = _template_ctx(**_device_params())  # 重发时保留设备和验证参数
    if not security.check_csrf(session, request.form.get("csrf_token")):  # 核对重发表单的防伪令牌
        ctx["error"] = "页面已过期，请刷新后重试"  # 令牌失效时提示刷新
        return render_template("register.html", **ctx), 403  # 拒绝重发并回到注册页
    email = request.form.get("email", "").strip().lower()  # 读取需要重新收码的邮箱
    pending = db.get_pending_registration(email)  # 找出之前暂存的注册申请
    if not pending or pending["expires_at"] < datetime.now():  # 没有申请或申请已经过期时
        ctx["error"] = "注册会话已过期，请重新填写注册信息"  # 提醒用户重新填写资料
        return render_template("verify_register.html", **ctx), 400  # 留在验证页展示原因
    return _registration_code(ctx, email)  # 沿用原有注册资料再次发码


@bp.post("/register/verify")  # 接收用户输入的注册验证码
@limiter.limit("10 per hour")  # 每小时最多提交十次注册验证
def register_verify():  # 验证收件人身份并完成注册
    ctx = _template_ctx(**_device_params())  # 沿用原有设备和登录参数
    if not security.check_csrf(session, request.form.get("csrf_token")):  # 检查注册验证页的防伪令牌
        ctx["error"] = "页面已过期，请刷新后重试"  # 提示刷新后重试
        return render_template("verify_register.html", **ctx), 403  # 令牌失效时拒绝本次注册验证

    email = request.form.get("email", "").strip().lower()  # 取回注册时使用的邮箱
    supplied = request.form.get("code", "").strip()  # 去掉输入验证码两端的空白
    pending = db.get_pending_registration(email)  # 读取暂存的昵称和密码哈希等信息
    if not pending or pending["expires_at"] < datetime.now():  # 确认暂存资料还没超时
        ctx["error"] = "注册会话已过期，请重新填写注册信息"  # 过期后要从填写注册资料开始
        ctx["masked_email"] = _mask_email(email) if email else ""  # 有邮箱就遮住部分字符再展示
        ctx["email"] = email  # 保留提交的原始收件地址
        return render_template("verify_register.html", **ctx), 400  # 注册申请无效时停留在验证页
    if db.get_account_by_email(email):  # 等待邮件期间这个邮箱可能已经注册成功
        db.delete_pending_registration(email)  # 删掉不再需要的临时资料
        ctx["notice"] = "该邮箱已注册，请直接登录"  # 提示该邮箱可以直接登录
        return render_template("login.html", **ctx)  # 切换到登录表单

    ok, message = _verify_email_code(email, "register", supplied)  # 只用注册用途的验证码核对本次提交
    if not ok:  # 输入错误或已经过期时
        ctx["error"] = message  # 把核验失败原因交给页面
        ctx["email"] = email  # 保留邮箱供再次验证
        ctx["masked_email"] = _mask_email(email)  # 展示时仍要遮住邮箱名的一部分
        return render_template("verify_register.html", **ctx), 401  # 验证未通过，回到输入验证码的页面

    account_id = db.create_account(email, pending["password_hash"], pending["username"])  # 用刚验证的邮箱和暂存的资料正式创建账号
    db.delete_pending_registration(email)  # 注册完成后清掉临时记录
    db.add_admin_log("system", "register", email, f"account_id={account_id}",  # 在后台日志中记下新账号编号和注册邮箱
                     request.remote_addr, account_id=account_id)  # 补充来源地址和账号编号，便于核对记录归属
    ctx["notice"] = "注册成功，请使用新账号登录"  # 提示用户使用新账号登录
    ctx["email"] = email  # 预先填入刚注册的邮箱
    return render_template("login.html", **ctx)  # 注册完成后展示登录页


# ---------------------------------------------------------------------------
# 账号中心
# ---------------------------------------------------------------------------
def _start_web_session(account_id):  # 建立一个能在服务端撤销的网页会话
    # 在服务端登记网页会话，使管理员封禁也能撤销已经发出的 Cookie。
    jti = secrets.token_hex(16)  # 用十六个随机字节生成会话编号
    ttl = int(current_app.permanent_session_lifetime.total_seconds())  # 把 Flask 设置的会话时长换算成整秒
    db.create_session(jti, account_id, "web", "access", ttl, login_ip=request.remote_addr or "")  # 登记网页访问会话，同时更新最近登录地址和时间
    session.update(account_id=account_id, web_session_id=jti)  # 在浏览器会话里关联账号和服务端会话编号
    session.permanent = True  # 按应用配置的期限保留网页登录


@bp.before_request  # 每次处理账号相关请求前检查登录状态
def enforce_web_session():  # 拦住已经过期、撤销或不再有效的网页登录
    if not request.path.startswith("/account") or not session.get("account_id"):  # 其他页面或会话里没有账号编号时无需查库
        return None  # 让后面的页面自行处理未登录情况
    account_id = session["account_id"]  # 取出浏览器会话关联的账号
    account = db.get_account(account_id)  # 读取数据库里的最新账号状态
    if account:  # 账号仍然存在才需要检查封禁期限
        account = db.expire_ban_if_needed(account)  # 已经到期的封禁在这里自动解除
    jti = session.get("web_session_id")  # 取出这次浏览器登录的会话编号
    if account and account["status"] == "active" and jti and db.session_valid(jti, account_id, "web"):  # 账号正常且对应的网页会话仍有效才放行
        return None  # 交给实际的账号页面继续处理
    session.pop("account_id", None)  # 无效登录先移除浏览器里的账号编号
    session.pop("web_session_id", None)  # 同时清除旧会话编号
    ban = db.ban_payload(account) if account else None  # 账号还在时检查是否需要解释封禁原因
    if ban:  # 被封禁的用户需要看到具体说明
        return render_template("error.html", message=ban["message"]), 403  # 展示封禁原因并拒绝访问账号页
    return redirect("/")  # 其他无效登录回到官网首页


@bp.get("/account")  # 打开账号中心
def account():  # 汇总个人资料、授权和登录设备
    account_id = session.get("account_id")  # 从网页会话读取当前账号编号
    if not account_id:  # 没有登录时无法查看资料
        return redirect("/")  # 回到官网首页
    acc = db.get_account(account_id)  # 按编号重新查询个人资料
    if not acc:  # 账号可能已在其他地方被删除
        session.pop("account_id", None)  # 清理失效的账号编号
        session.pop("web_session_id", None)  # 一并清掉网页会话编号
        return redirect("/")  # 回到首页避免显示已删除的资料
    return render_template(  # 准备账号中心页面
        "account.html",  # 指定个人账号模板
        **_template_ctx(account=acc, license=db.license_payload(account_id),  # 放入账号资料和当前卡密授权信息
                        devices=db.list_devices(account_id),  # 列出使用过的设备与有效状态
                        notice=request.args.get("notice", "")),  # 接收兑换等操作返回的提示
    )  # 返回生成好的账号中心页面


@bp.post("/account/redeem")  # 接收用户提交的卡密
@limiter.limit("5 per minute")  # 每分钟最多发起五次兑换
def account_redeem():  # 给当前账号兑换或续期
    account_id = session.get("account_id")  # 从会话确认要给谁兑换
    if not account_id:  # 没有登录就无法绑定卡密
        return redirect("/")  # 引导回到首页
    if not security.check_csrf(session, request.form.get("csrf_token")):  # 核对兑换表单的防伪令牌
        return redirect(url_for("web_auth.account", notice="页面已过期，请重试"))  # 校验失败时回账号中心提示重试
    code = request.form.get("code", "")  # 读取用户输入的卡密
    if not allow_account_request("redeem", account_id):  # 再按账号单独检查兑换频率
        return redirect(url_for("web_auth.account", notice="兑换过于频繁，请一分钟后重试"))  # 超过账号限额就提醒一分钟后再试
    result = db.redeem_card(code, account_id)  # 交给数据库核对卡密并更新授权
    return redirect(url_for("web_auth.account", notice=result["message"]))  # 回到账号中心展示成功或失败的具体说明


# 从会话获取账号，并处理失效或不可用账号。
def _signed_account() -> dict | None:  # 给改密和注销等页面提供当前账号资料
    account_id = session.get("account_id")  # 查找会话中的账号编号
    if not account_id:  # 没有账号编号说明当前未登录
        return None  # 让调用方决定如何引导用户
    return db.get_account(account_id)  # 按编号查询实际账号，已删除时也会返回空值


@bp.get("/account/password")  # 打开修改密码的表单
def account_password():  # 准备改密页面
    account = _signed_account()  # 读取当前登录的账号
    if not account:  # 未登录或账号已不存在时
        return redirect("/")  # 回到官网首页
    return render_template("account_password.html",  # 使用修改密码模板
                           **_template_ctx(account=account,  # 带上收验证码需要的账号资料
                                           notice=request.args.get("notice", "")))  # 显示网址里附带的操作提示


@bp.get("/account/delete")  # 打开账号注销确认页
def account_delete_page():  # 展示注销前要核对的信息
    account = _signed_account()  # 读取当前登录账号的资料
    if not account:  # 账号不存在或没有登录时
        return redirect("/")  # 回到首页，避免误显示注销表单
    return render_template("account_delete.html",  # 使用账号注销模板
                           **_template_ctx(account=account,  # 带上当前账号和公共表单参数
                                           notice=request.args.get("notice", "")))  # 展示上一步传来的提示


@bp.post("/account/send-code")  # 改密和注销共用这个发码地址
@limiter.limit("6 per hour")  # 每小时最多申请六次账号操作验证码
def account_send_code():  # 把验证码发到当前账号绑定的邮箱
    account = _signed_account()  # 从会话查询账号，收件人由服务端决定
    if not account:  # 没有有效账号时不能发送
        return redirect("/")  # 回到官网首页
    action = request.form.get("action", "password")  # 未指定用途时默认修改密码
    template = "account_password.html" if action == "password" else "account_delete.html"  # 发码后回到对应的改密或注销表单
    ctx = _template_ctx(account=account)  # 准备当前账号和公共页面信息
    if not security.check_csrf(session, request.form.get("csrf_token")):  # 发送之前核对表单防伪令牌
        ctx["error"] = "页面已过期，请刷新后重试"  # 令牌失效就提示刷新
        return render_template(template, **ctx), 403  # 拒绝发码并返回对应表单
    purpose = "reset" if action == "password" else "delete"  # 改密使用重置验证码，其他情况按注销处理
    _sent, message = _send_code(account["email"], purpose, request.remote_addr or "")  # 按账号邮箱和选定用途申请验证码
    ctx["notice"] = message  # 把发送结果交给页面显示
    return render_template(template, **ctx)  # 继续留在原表单等待输入


@bp.post("/account/password")  # 接收改密确认表单
@limiter.limit("8 per hour")  # 每小时最多提交八次改密请求
def account_change_password():  # 用邮箱验证码确认后更新密码
    account = _signed_account()  # 读取当前已登录的账号
    if not account:  # 没有登录账号时不能改密
        return redirect("/")  # 回到官网首页
    ctx = _template_ctx(account=account)  # 准备改密失败时需要的页面参数
    if not security.check_csrf(session, request.form.get("csrf_token")):  # 核对当前表单令牌
        ctx["error"] = "页面已过期，请刷新后重试"  # 提醒刷新已过期的页面
        return render_template("account_password.html", **ctx), 403  # 令牌不匹配时拒绝改密
    code = request.form.get("code", "").strip()  # 读取邮箱发来的验证码
    new_password = request.form.get("new_password", "")  # 原样读取新密码
    confirm = request.form.get("confirm_password", "")  # 取第二遍输入供核对
    if len(new_password) < 8:  # 检查新密码的最低长度
        ctx["error"] = "新密码至少 8 位"  # 提醒至少填写八个字符
        return render_template("account_password.html", **ctx), 400  # 密码太短就回到原表单
    if new_password != confirm:  # 核对两次密码输入是否一致
        ctx["error"] = "两次输入的新密码不一致"  # 提示重新检查两次输入
        return render_template("account_password.html", **ctx), 400  # 两次输入不一致时暂不核销验证码
    ok, message = _verify_email_code(account["email"], "reset", code)  # 核对发给当前账号的改密验证码
    if not ok:  # 验证没有通过时
        ctx["error"] = message  # 展示验证码无效的原因
        return render_template("account_password.html", **ctx), 401  # 返回改密页，等待用户重新验证
    db.set_password(account["id"], security.hash_password(new_password))  # 计算新密码哈希再替换账号中的旧值
    db.revoke_all_sessions(account["id"])  # 同时撤销网页和客户端的旧会话
    db.add_admin_log("system", "password_changed", account["email"], "通过邮箱验证码修改密码",  # 在后台记录通过邮件验证改密的事件
                     request.remote_addr or "", account_id=account["id"])  # 补充来源地址和实际账号编号
    session.pop("account_id", None)  # 移除当前浏览器会话里的账号身份
    return redirect("/")  # 回到首页，下次使用需要重新登录


@bp.post("/account/delete")  # 接收永久注销账号的确认表单
@limiter.limit("5 per hour")  # 每小时最多提交五次注销请求
def account_delete_submit():  # 确认注销意愿并验证邮箱
    account = _signed_account()  # 以当前登录账号为注销对象
    if not account:  # 没有有效账号就不允许注销
        return redirect("/")  # 回到官网首页
    ctx = _template_ctx(account=account)  # 准备注销页面要用的账号资料
    if not security.check_csrf(session, request.form.get("csrf_token")):  # 核对本次注销请求的表单令牌
        ctx["error"] = "页面已过期，请刷新后重试"  # 提醒用户刷新后重试
        return render_template("account_delete.html", **ctx), 403  # 防伪校验不通过时停止注销
    code = request.form.get("code", "").strip()  # 读取邮箱验证码
    confirm_text = request.form.get("confirm_text", "").strip()  # 取出用户手动填写的确认文字
    if confirm_text not in ("注销", "DELETE"):  # 两种界面语言都要由用户手动输入对应的注销确认语
        ctx["error"] = "请输入「注销」两个字确认操作"  # 提示填写正确的确认词
        return render_template("account_delete.html", **ctx), 400  # 缺少确认时回到表单，保留验证码可用次数
    ok, message = _verify_email_code(account["email"], "delete", code)  # 只核对发给当前账号的注销验证码
    if not ok:  # 验证码核验失败时
        ctx["error"] = message  # 显示失败原因
        return render_template("account_delete.html", **ctx), 401  # 拒绝注销并允许重新验证
    db.delete_account(account["id"])  # 由数据库统一删除账号及相关数据
    session.pop("web_session_id", None)  # 清除浏览器中的网页会话编号
    session.pop("account_id", None)  # 同时移除账号编号
    return redirect("/")  # 注销结束后回到首页


@bp.post("/logout")  # 退出网页登录只接受 POST 请求
def logout():  # 结束当前浏览器的账号会话
    if not security.check_csrf(session, request.form.get("csrf_token")):  # 先检查退出表单附带的防伪令牌
        return redirect(url_for("web_auth.account", notice="页面已过期，请重试"))  # 令牌失效时回到账号中心提示重试
    # 只退出用户态，不影响同一浏览器里的后台登录
    jti = session.pop("web_session_id", None)  # 取出会话编号，同时从浏览器会话移除
    if jti:  # 有对应编号才需要通知数据库
        db.revoke_session(jti)  # 只撤销这次网页登录
    session.pop("account_id", None)  # 清除当前浏览器保存的账号编号
    return redirect("/")  # 退出后打开官网首页
