"""后台管理系统 —— 竖向侧边导航，服务端渲染 + CSRF。"""  # 这里处理后台登录、账号管理和版本发布等请求

# 后台管理路由：先检查管理员会话和访问限制，再执行账号、卡密、版本等管理操作。

import os  # 查看厂商密钥是否交给环境变量管理
import re  # 检查主机名和表单内容的格式
import time  # 让失败的登录请求稍后再返回
import secrets  # 生成随机的后台会话编号
import hashlib  # 计算保存在数据库里的会话摘要
from functools import wraps  # 给视图加登录检查时保留原函数的信息

from flask import (Blueprint, abort, g, redirect, render_template, request,  # 引入后台路由、请求处理和页面渲染工具
                   session, url_for)  # 使用浏览器会话并根据路由名生成网址

import config  # 读取站点设置和本地密钥配置
import db  # 查询和更新后台管理的数据
import mailer  # 核对发件邮箱是否可用
import security  # 检查密码和表单防伪令牌
from releases import (current_release, local_release, sync_build_history, uses_local_setup,  # 获取当前版本、同步构建记录并识别本站安装包
                      valid_download, version_number)  # 校验下载地址，把版本号转成可比较的数字
from extensions import limiter  # 限制登录和修改设置的请求频率

bp = Blueprint(  # 把所有后台页面放在同一个 Flask 蓝图里
    "admin", __name__, url_prefix="/admin",  # 后台网址统一以 /admin 开头
    template_folder=str(config.ROOT_DIR / "admin" / "templates"),  # 从后台的模板目录读取页面
    static_folder=str(config.ROOT_DIR / "admin" / "static"),  # 在这里找后台专用样式和脚本
    static_url_path="/admin-static",  # 给这些静态资源分配单独的网址前缀
)  # 后台蓝图配置完成


def _client_ip() -> str:  # 取得这次请求直接连接过来的地址
    return request.remote_addr or ""  # 没有来源地址时用空串


@bp.before_app_request  # 匹配到具体视图前先检查所有请求
def restrict_admin_to_loopback():  # 限制哪些请求能进入管理后台
    """仅允许本机直连后台，覆盖静态资源、登录、注销以及 /admin 的自动跳转。"""  # 登录页和后台资源也走同样的本机检查
    if request.blueprint != bp.name and request.path != "/admin" and not request.path.startswith("/admin/"):  # 排除既不属于后台蓝图、路径也不在后台下的请求
        return  # 普通网站和接口请求继续原有流程
    # 同时校验连接来源和访问地址，局域网用户即使持有管理员 Cookie 也不能访问。
    if (_client_ip() not in ("127.0.0.1", "::1", "::ffff:127.0.0.1")  # 检查来源是不是 IPv4 或 IPv6 的本机回环地址
            or not re.fullmatch(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?", request.host, re.I)  # 访问的主机名也要指向本机，末尾可以带端口
            or any(name in request.headers for name in  # 检查请求头里是否带转发标记
                   ("Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "X-Real-IP"))):  # 这些常见代理请求头出现任意一个就拒绝
        abort(404)  # 对不符合条件的访问统一显示找不到页面
    # 仅本机后台首页在会话过期后引导重新登录，其他受保护路径仍隐藏。
    public_login = request.endpoint == "admin.login" or (  # 列出本机尚未登录时可以打开的入口
        request.endpoint == "admin.static" and (request.view_args or {}).get("filename") == "admin.css"  # 除登录页外，只放行登录所需的后台样式表
    )  # 免登录范围判断结束
    if not public_login and not _admin_active():  # 其他后台入口必须先验证管理员会话
        if request.path in {"/admin", "/admin/"} and request.method in {"GET", "HEAD"}:  # 未登录时直接打开后台首页可以转到登录页
            return redirect(url_for("admin.login"))  # 引导管理员先登录
        abort(404)  # 其他受保护地址对未登录用户返回找不到页面
    # 桌面浏览器的表单只接受同源提交。兼容不提供 Origin 的客户端，仍校验 CSRF。
    if request.method not in {"GET", "HEAD", "OPTIONS"}:  # 可能修改数据的请求还要核对来源
        origin = request.headers.get("Origin")  # 读取浏览器报告的请求来源
        site = request.headers.get("Sec-Fetch-Site")  # 读取浏览器判断的站点关系
        # 旧页面的 no-referrer 可能把 Origin 序列化为 null。仅接受浏览器明确标注的
        # 同源提交，后续仍须通过各表单的 CSRF 校验。
        hidden_origin = origin == "null" and site == "same-origin"  # 浏览器隐藏了来源但明确标为同源时单独处理
        if (site in {"cross-site", "same-site"}  # 即使是同一站点的其他来源也不能提交
                or (origin and origin != request.host_url.rstrip("/") and not hidden_origin)):  # 有明确来源时与当前网址核对，保留上面的同源例外
            if request.endpoint == "admin.login":  # 登录请求来源不对时给出恢复方法
                return render_template("admin_login.html", **_ctx(  # 重新展示后台登录页
                    error="登录请求来源不匹配，请从本机后台重新打开登录页再试。")), 403  # 提示从本机重新打开，并返回禁止访问状态
            abort(403)  # 其他来源不符的提交直接拒绝


# 与网页 Cookie 的有效期一致。只在访问后台时续期，不受普通网页流量影响。
_ADMIN_IDLE = 7 * 86400  # 后台连续七天没有活动就过期，单位为秒


def _sid_hash(sid):  # 把管理员会话编号换成查库用的摘要
    return hashlib.sha256(sid.encode("ascii")).digest()  # 对随机编号的 ASCII 字节计算 SHA-256


def _end_admin(state):  # 清理当前管理员身份和登录状态
    sid = state.pop("admin_sid", None)  # 取出会话编号，同时从浏览器会话里移除
    if sid:  # 有编号时同步清理服务端记录
        db.revoke_admin_session(_sid_hash(sid))  # 按摘要撤销对应的后台会话
    for key in ("is_admin", "admin_id", "admin_name", "key_notice", "card_notice", "card_error"):  # 退出管理员状态时只移除后台相关的标记
        state.pop(key, None)  # 没有这个字段时也能正常退出


def _begin_admin(state, admin_id, username, *, revoke_all=False):  # 建立新的管理员会话，可选同时撤销其他登录
    _end_admin(state)  # 先清掉当前浏览器原有的后台身份
    sid = secrets.token_urlsafe(32)  # 生成新的随机会话编号
    db.create_admin_session(_sid_hash(sid), admin_id, _ADMIN_IDLE, revoke_all)  # 数据库只接收摘要、管理员编号和有效期等信息
    state.update(is_admin=True, admin_id=admin_id, admin_name=username, admin_sid=sid)  # 在当前浏览器会话中记下管理员身份和会话编号
    state["_permanent"] = True  # 允许浏览器关闭后保留登录状态
    state.pop("csrf_token", None)  # 登录前的表单令牌不再沿用
    security.new_csrf_token(state)  # 为新身份准备新的表单防伪令牌


def _admin_active():  # 核对当前后台登录是否仍然有效
    sid = session.get("admin_sid")  # 取出登录时发放的随机编号
    uid = session.get("admin_id")  # 取出管理员账号编号
    if sid and uid:  # 两个编号齐全才能继续校验
        # 请求入口与视图装饰器共用一次校验，不跨请求缓存。
        if g.get("verified_admin") == (uid, sid):  # 同一个请求里已经核对过这组编号时直接复用
            return True  # 避免在同一次请求中重复查询数据库
        if db.touch_admin_session(_sid_hash(sid), uid, _ADMIN_IDLE):  # 核对数据库中的会话，并给有效登录续期
            g.verified_admin = (uid, sid)  # 只在本次请求内记住核验结果
            return True  # 管理员身份有效
    if sid or session.get("is_admin"):  # 会话失效但浏览器里还留着旧标记时
        _end_admin(session)  # 把过期的后台身份清干净
    return False  # 请调用方按未登录处理


def admin_required(view):  # 给需要管理员登录的页面加一道检查
    @wraps(view)  # 保留原视图名，方便 Flask 识别路由
    def wrapper(*args, **kwargs):  # 接收路由传给原视图的所有参数
        if not _admin_active():  # 先验证管理员会话
            abort(404)  # 未登录时隐藏这个后台地址
        session.modified = True  # 让浏览器会话随这次访问更新
        return view(*args, **kwargs)  # 把参数原样转交给实际的后台处理函数

    return wrapper  # 以后访问该视图都会先经过上面的检查


def _csrf_ok() -> bool:  # 检查后台表单是否来自当前会话
    return security.check_csrf(session, request.form.get("csrf_token"))  # 把提交的防伪令牌与会话中的令牌比对


def _ctx(**kw):  # 生成后台各页共用的模板参数
    from datetime import datetime  # 取当前时间供页面判断过期状态

    ctx = {  # 先准备所有页面都有的字段
        "admin_name": session.get("admin_name", ""),  # 侧栏显示当前管理员名称
        "csrf_token": security.new_csrf_token(session),  # 表单提交时要带回这个防伪令牌
        "contact_email": config.CONTACT_EMAIL,  # 需要帮助时显示的联系邮箱
        "now": datetime.now(),  # 各处的时间判断共用同一时刻
        "active": "",  # 默认不高亮任何菜单
    }  # 公共字段配置结束
    ctx.update(kw)  # 再加入当前页面的数据，允许覆盖默认值
    return ctx  # 把整理好的参数交给模板


@bp.route("/login", methods=["GET", "POST"])  # 打开登录页和提交凭据共用这个地址
@limiter.limit("5 per minute", methods=["POST"])  # 每分钟最多提交五次登录请求
def login():  # 处理后台登录
    if _admin_active():  # 已有有效登录就跳过表单
        return redirect(url_for("admin.dashboard"))  # 直接打开后台总览
    if request.method == "GET":  # 首次访问只展示表单
        return render_template("admin_login.html", **_ctx())  # 带上公共参数和防伪令牌

    if not _csrf_ok():  # 提交时先核对防伪令牌
        return render_template("admin_login.html", **_ctx(error="页面已过期，请刷新")), 403  # 校验不通过就提示刷新页面
    username = request.form.get("username", "").strip()  # 去掉用户名两头的空白
    password = request.form.get("password", "")  # 密码按原样读取，保留可能有意义的空格
    admin = db.get_admin(username)  # 按用户名查管理员记录
    if not admin or not security.verify_password(password, admin["password_hash"]):  # 账号不存在或密码不符时统一处理
        time.sleep(1)  # 失败时等一秒再回应
        db.add_admin_log(username or "unknown", "admin_login_failed", username, "", _client_ip())  # 记下失败的用户名和来源地址
        return render_template("admin_login.html", **_ctx(error="用户名或密码错误")), 401  # 统一提示账号或密码错误，避免透露账号是否存在

    # 不清空整个会话，避免把同一浏览器里的普通用户登录一起注销
    _begin_admin(session, admin["id"], admin["username"])  # 用数据库里的管理员资料建立新会话
    db.add_admin_log(admin["username"], "admin_login", "admin", "登录成功", _client_ip())  # 记录成功登录的管理员和地址
    return redirect(url_for("admin.dashboard"))  # 登录后打开后台总览


@bp.post("/logout")  # 退出操作只接收表单提交
def logout():  # 结束当前后台登录
    if not _csrf_ok():  # 先检查退出请求的防伪令牌
        abort(403)  # 令牌不匹配就拒绝退出请求
    active = _admin_active()  # 在清理之前确认是否处于登录状态
    name = session.get("admin_name", "")  # 先记下操作人，供退出日志使用
    _end_admin(session)  # 清掉浏览器和数据库中的会话
    if active:  # 原会话有效才记录退出事件
        db.add_admin_log(name, "admin_logout", "admin", "", _client_ip())  # 留下管理员姓名和来源地址
    return redirect(url_for("admin.login"))  # 回到管理员登录页


@bp.get("/")  # 打开后台根目录时显示总览
@admin_required  # 只允许已登录的管理员查看
def dashboard():  # 汇总账号、卡密和近期活动
    stats = db.count_accounts()  # 统计账号总数和各状态数量
    cards = db.count_cards()  # 统计卡密使用情况
    return render_template(  # 准备渲染总览页面
        "dashboard.html",  # 使用后台总览模板
        **_ctx(active="dashboard", stats=stats, cards=cards,  # 高亮总览菜单，传入两组统计数据
               events=db.recent_events(30), bans=db.list_ban_records(10)),  # 再显示最近三十条事件和十条封禁记录
    )  # 返回生成好的总览页面


# ---------------------------------------------------------------------------
# 账号
# ---------------------------------------------------------------------------
@bp.get("/accounts")  # 打开账号管理页
@admin_required  # 先检查管理员是否登录
def accounts():  # 列出账号并支持按关键字筛选
    keyword = request.args.get("q", "").strip()  # 从网址读取搜索词，去掉首尾空白
    return render_template("accounts.html",  # 使用账号管理模板
                           **_ctx(active="accounts", accounts=db.list_accounts(keyword),  # 高亮账号菜单，按关键字查询匹配账号
                                  keyword=keyword))  # 搜索框保留本次输入


@bp.post("/accounts/<int:account_id>/ban")  # 从网址中取出要封禁的账号编号
@admin_required  # 限制为管理员操作
def ban_account(account_id: int):  # 手动封禁指定账号
    if not _csrf_ok():  # 确认表单属于当前会话
        abort(403)  # 令牌不匹配时拒绝提交
    try:  # 尝试把表单里的天数转成整数
        days = max(1, min(int(request.form.get("days", "1")), 365))  # 封禁天数最少一天，最多三百六十五天
    except ValueError:  # 填写的内容不能转成整数时
        days = 1  # 按一天处理
    reason = request.form.get("reason", "").strip()[:255] or "管理员封禁"  # 理由最多 255 个字符，留空则用默认说明
    note = request.form.get("note", "").strip()[:2000]  # 额外说明最多保留两千个字符
    target = db.get_account(account_id)  # 读取账号资料，稍后要用邮箱记日志
    if not target:  # 确认账号仍然存在
        abort(404)  # 找不到就返回 404
    db.ban_account(account_id, days, reason, note,  # 按指定时长和原因执行封禁
                   operator=session.get("admin_name", "admin"), ban_type="manual")  # 记下操作人并标明是手动封禁
    db.add_admin_log(session.get("admin_name", ""), "ban_account", target["email"],  # 将封禁操作关联到目标邮箱
                     f"days={days} reason={reason}", _client_ip(), account_id=account_id)  # 记录天数、理由和地址，用账号编号核实日志归属
    return redirect(url_for("admin.accounts", q=request.form.get("q", "")))  # 带着原有筛选条件回到账号列表


@bp.post("/accounts/<int:account_id>/unban")  # 接受指定账号的解封请求
@admin_required  # 仅管理员能解封
def unban(account_id: int):  # 手动解除账号封禁
    if not _csrf_ok():  # 核对解封表单的防伪令牌
        abort(403)  # 校验失败就停止操作
    target = db.get_account(account_id)  # 按编号查询目标账号
    if not target:  # 账号已经不存在时
        abort(404)  # 返回找不到账号
    note = request.form.get("note", "").strip()[:2000]  # 读取解封备注，最多两千个字符
    db.unban_account(account_id, operator=session.get("admin_name", "admin"), note=note)  # 恢复账号并留下操作人和说明
    db.add_admin_log(session.get("admin_name", ""), "unban_account", target["email"],  # 在后台日志里记下谁解封了哪个账号
                     note, _client_ip(), account_id=account_id)  # 附上备注、来源地址和账号编号
    return redirect(url_for("admin.accounts", q=request.form.get("q", "")))  # 回到解封前的搜索结果


@bp.post("/accounts/<int:account_id>/unbind")  # 接受指定账号的设备解绑请求
@admin_required  # 解绑需要管理员身份
def unbind(account_id: int):  # 解除账号与设备的绑定
    if not _csrf_ok():  # 核对表单防伪令牌
        abort(403)  # 校验失败时拒绝解绑
    target = db.get_account(account_id)  # 先查出需要解绑的账号
    if not target:  # 检查是否还存在
        abort(404)  # 不存在就返回 404
    db.unbind_device(account_id, operator=session.get("admin_name", "admin"))  # 解绑设备并记下是哪位管理员执行的
    db.add_admin_log(session.get("admin_name", ""), "unbind_device", target["email"],  # 按目标邮箱记录这次解绑
                     "解绑设备并吊销会话", _client_ip(), account_id=account_id)  # 日志注明解绑也会撤销已有登录
    return redirect(url_for("admin.accounts", q=request.form.get("q", "")))  # 回到原来的账号筛选结果


@bp.post("/accounts/<int:account_id>/password")  # 接受管理员为账号重设密码的请求
@admin_required  # 只有管理员能在这里改用户密码
def reset_password(account_id: int):  # 为指定用户重置密码
    if not _csrf_ok():  # 验证本次改密表单
        abort(403)  # 防伪令牌不匹配就拒绝
    target = db.get_account(account_id)  # 查询目标账号资料
    if not target:  # 确认该账号仍然存在
        abort(404)  # 找不到就返回 404
    password = request.form.get("password", "")  # 原样读取管理员填写的新密码
    if len(password) < 8:  # 密码至少要有八个字符
        abort(400)  # 太短时返回参数错误
    db.set_password(account_id, security.hash_password(password))  # 算出新密码的哈希值再保存
    db.revoke_all_sessions(account_id)  # 让这个账号在所有设备上重新登录
    db.add_admin_log(session.get("admin_name", ""), "reset_password", target["email"],  # 记下管理员和被重置的账号
                     "管理员重置用户密码", _client_ip(), account_id=account_id)  # 日志里只写操作说明，避免留下密码
    return redirect(url_for("admin.accounts", q=request.form.get("q", "")))  # 保留搜索词回到账号列表


@bp.post("/accounts/<int:account_id>/delete")  # 接受指定账号的永久删除请求
@admin_required  # 只有登录的管理员可以操作
def delete_account(account_id: int):  # 删除账号及其关联资料
    if not _csrf_ok():  # 核对删除表单的防伪令牌
        abort(403)  # 校验失败时不允许删除
    if not db.delete_account(account_id, operator=session.get("admin_name") or "admin"):  # 由数据库统一清理数据并记下执行删除的管理员
        abort(404)  # 目标不存在时返回 404
    return redirect(url_for("admin.accounts"))  # 删除后回到完整账号列表


@bp.get("/bans")  # 后台查看封禁历史的入口
@admin_required  # 封禁记录仅管理员可见
def bans():  # 展示最近的账号封禁记录
    return render_template("bans.html", **_ctx(active="bans", records=db.list_ban_records(300)))  # 最多取三百条记录并高亮封禁菜单


# ---------------------------------------------------------------------------
# 卡密
# ---------------------------------------------------------------------------
@bp.route("/cards", methods=["GET", "POST"])  # 查询和生成卡密共用一个页面
@admin_required  # 先检查管理员身份
def cards():  # 管理卡密的生成与查询
    generated = []  # 普通查看时没有本次新生成的卡密
    if request.method == "POST":  # 只有提交表单才会生成新卡
        if not _csrf_ok():  # 生成之前核对防伪令牌
            abort(403)  # 校验失败就拒绝生成
        plan = request.form.get("plan", "month")  # 没有选择卡种时默认月卡
        days_map = {"day": 1, "month": 30, "year": 365}  # 把三种卡换算成固定的有效天数
        if plan not in days_map:  # 检查提交的卡种是否支持
            abort(400)  # 未知卡种直接返回参数错误
        try:  # 尝试读取生成数量
            count = max(1, min(int(request.form.get("count", "1")), 100))  # 每次最多一百张，最少一张
        except ValueError:  # 数量填的不是整数时
            count = 1  # 按一张处理
        generated = db.create_cards(plan, days_map[plan], count,  # 根据卡种、天数和数量批量生成
                                    session.get("admin_name", "admin"))  # 把当前管理员记为创建人
        db.add_admin_log(session.get("admin_name", ""), "create_cards", plan,  # 在后台留下批量生成记录
                         f"count={count}", _client_ip())  # 只记录请求数量和来源地址，避免写入完整卡密
    keyword = request.args.get("q", "").strip()  # 读取卡密尾号搜索词
    return render_template("cards.html",  # 使用卡密管理模板
                           **_ctx(active="cards", cards=db.list_cards(keyword), notice=session.pop("card_notice", None),  # 查询匹配卡密，取出上次操作提示后立即清除
                                  card_error=session.pop("card_error", None), extensions=db.CARD_EXTENSIONS,  # 只在这次打开列表时显示上次操作失败的原因
                                  keyword=keyword, generated=generated))  # 保留筛选条件、生成结果和可以选择的加时档位


@bp.post("/cards/<int:card_id>/extend")  # 只接受针对指定卡密的加时表单
@admin_required  # 先确认当前会话已经登录后台
def extend_card(card_id: int):  # 处理管理员提交的卡密加时申请
    if not _csrf_ok():  # 确认这张表单确实来自当前后台会话
        abort(403)  # 表单令牌不对就拒绝操作
    days = request.form.get("days", "")  # 取出管理员选中的时长
    revision = request.form.get("revision", "")  # 读取页面打开时记录的卡密状态
    if days not in {str(n) for n in db.CARD_EXTENSIONS} or not re.fullmatch(r"(unused|used):[0-9]{1,10}", revision):  # 只允许预设天数，并要求提交原始状态
        abort(400)  # 表单缺项或数值不合法就停止
    ok, message = db.extend_card(card_id, int(days), revision, session["admin_name"], _client_ip())  # 数据库里核对状态、延长授权并记录操作人
    session["card_notice" if ok else "card_error"] = message  # 把成功提示和错误提示分开保存
    return redirect(url_for("admin.cards", q=request.form.get("q", "")[-4:]))  # 返回原来的筛选列表，避免刷新时重复提交


@bp.post("/cards/<int:card_id>/delete")  # 用单独的提交地址处理卡密删除
@admin_required  # 删除前也要检查管理员身份
def delete_card(card_id: int):  # 核对管理员提交的卡密编号和确认信息再删除
    if not _csrf_ok():  # 检查删除表单的防伪令牌
        abort(403)  # 来源不对就拒绝删除
    tail = request.form.get("confirm_tail", "").strip()  # 读取手动输入的卡密尾号
    revision = request.form.get("revision", "")  # 同时取回页面加载时的状态
    if not re.fullmatch(r"[A-Za-z0-9]{4}", tail) or not revision:  # 核对尾号格式和状态标记是否齐全
        abort(400)  # 输入不符合要求就拒绝处理
    ok, message = db.delete_card(card_id, tail.upper(), revision, session["admin_name"], _client_ip())  # 把编号、尾号和状态交给数据库再次核对
    session["card_notice" if ok else "card_error"] = message  # 保留删除结果供列表页显示
    return redirect(url_for("admin.cards", q=request.form.get("q", "")[-4:]))  # 回到刚才查看的卡密列表


@bp.post("/cards/<int:card_id>/ban")  # 按卡密编号接收封禁或解封请求
@admin_required  # 限制为管理员操作
def ban_card(card_id: int):  # 处理单张卡密的封禁状态
    if not _csrf_ok():  # 核对这次提交的防伪令牌
        abort(403)  # 校验失败时拒绝请求
    action = request.form.get("action")  # 读取要封禁还是解封
    reason = request.form.get("reason", "").strip()  # 去掉封禁理由两头的空白
    if action not in ("ban", "unban") or (action == "ban" and not 1 <= len(reason) <= 160):  # 只支持这两种操作，封禁时理由为一到一百六十个字符
        abort(400)  # 动作或理由不合要求时停止
    if not db.set_card_ban(card_id, reason if action == "ban" else None,  # 封禁保存原因，解封传入空值清除原因
                           session.get("admin_name", ""), _client_ip()):  # 同时记录操作人和请求地址
        abort(404)  # 查不到对应卡密时返回 404
    session["card_notice"] = f"卡密 #{card_id} 已" + ("封禁" if action == "ban" else "解封")  # 暂存操作结果，回到列表时展示一次
    return redirect(url_for("admin.cards", q=request.form.get("q", "")))  # 回到原来的尾号筛选结果


@bp.post("/cards/<int:card_id>/toggle")  # 接收卡密启用或停用请求
@admin_required  # 只允许管理员修改
def toggle_card(card_id: int):  # 切换未兑换卡密的可用状态
    if not _csrf_ok():  # 核对表单防伪令牌
        abort(403)  # 令牌不匹配就拒绝修改
    status = request.form.get("status", "disabled")  # 没给状态时默认停用
    if status not in ("unused", "disabled"):  # 只允许启用为未使用或设为停用
        abort(400)  # 不接受其他状态值
    db.set_card_status(card_id, status)  # 让数据库按卡号和使用情况更新状态
    db.add_admin_log(session.get("admin_name", ""), "toggle_card", str(card_id),  # 记录谁操作了哪张卡
                     status, _client_ip())  # 附上目标状态和请求地址
    return redirect(url_for("admin.cards", q=request.form.get("q", "")))  # 保留原来的卡密搜索结果


@bp.get("/licenses")  # 打开授权管理页
@admin_required  # 只允许管理员查看授权资料
def licenses():  # 列出账号授权记录
    return render_template("licenses.html",  # 使用授权记录模板
                           **_ctx(active="licenses", licenses=db.list_licenses(300)))  # 高亮对应菜单，最多取三百条记录


# ---------------------------------------------------------------------------
# 日志 / 版本
# ---------------------------------------------------------------------------
@bp.get("/logs")  # 打开后台日志页
@admin_required  # 只有管理员可以查日志
def logs():  # 一起展示管理员操作和账号事件
    return render_template("logs.html",  # 使用日志查看模板
                           **_ctx(active="logs", admin_logs=db.list_admin_logs(200),  # 取最近两百条管理员操作
                                  events=db.recent_events(200)))  # 另取最近两百条账号事件


@bp.get("/model-logs")  # 打开模型调用记录页
@admin_required  # 模型日志只对管理员开放
def model_logs():  # 查看近期模型请求和用量
    return render_template("model_logs.html",  # 使用模型日志模板
                           **_ctx(active="model_logs", model_logs=db.list_model_logs(200)))  # 高亮菜单并取最近两百条调用记录


@bp.get("/codes")  # 打开邮箱验证码管理页
@admin_required  # 验证码记录仅限管理员查看
def codes():  # 按条件查询验证码
    show_all = request.args.get("all") == "1"  # 网址带有 all=1 时也看历史记录
    return render_template("codes.html",  # 使用验证码列表模板
                           **_ctx(active="codes",  # 标明当前所在菜单
                                  mail_configured=mailer.configured(),  # 让模板根据邮件配置决定是否遮住验证码
                                  codes=db.list_email_codes(include_used=show_all, limit=200),  # 按筛选条件最多取两百条验证码
                                  show_all=show_all))  # 刷新页面时保留所选的显示范围


# 只允许已知厂商写入配置，不向模板传入密钥。
KEY_PORTALS = {  # 列出每家厂商的显示名称和密钥申请地址
    "deepseek": ("DeepSeek", "https://platform.deepseek.com/api_keys"),  # DeepSeek 的密钥管理页
    "openai": ("OpenAI", "https://platform.openai.com/api-keys"),  # OpenAI 的密钥管理页
    "gemini": ("Google Gemini", "https://aistudio.google.com/apikey"),  # 在 Google AI Studio 申请 Gemini 密钥
    "glm": ("智谱 GLM", "https://bigmodel.cn/usercenter/proj-mgmt/apikeys"),  # 智谱平台的 GLM 密钥管理页
}  # 厂商入口列表结束


@bp.route("/api-keys", methods=["GET", "POST"])  # 打开或提交后台模型密钥设置
@admin_required  # 先核对管理员身份
@limiter.limit("10 per minute", methods=["POST"])  # 每分钟最多提交十次密钥操作
def api_keys():  # 配置平台供卡密用户调用的模型密钥
    from .api import MODELS  # 复用接口提供的模型清单

    selected = (request.form if request.method == "POST" else request.args).get("provider")  # 提交时从表单取厂商，打开页面时从网址取
    deleting = (request.form if request.method == "POST" else request.args).get("operation") == "delete"  # 同样从表单或网址判断是否要删除密钥
    if request.endpoint == "admin.settings_page" and selected is None:  # 兼容从旧设置页进入且未指定厂商的情况
        selected = "deepseek"  # 旧入口默认选中 DeepSeek
    if selected is not None and selected not in KEY_PORTALS:  # 拒绝未列出的厂商编号
        abort(400)  # 返回参数错误
    error = ""  # 首次打开时没有错误提示
    if request.method == "POST":  # 只有提交表单才修改密钥
        if not _csrf_ok():  # 先核对防伪令牌
            abort(403)  # 校验失败就拒绝修改
        if not selected:  # 提交时必须选中具体厂商
            abort(400)  # 缺少厂商就无法保存
        admin = db.get_admin_by_id(session.get("admin_id", 0))  # 按会话中的编号重新查询管理员
        if not admin:  # 找不到当前管理员时
            abort(403)  # 拒绝继续操作
        setting = config.PROVIDER_KEYS[selected]  # 取出这家厂商对应的配置项名
        key = request.form.get("api_key", "").strip()  # 去掉密钥前后的空白
        if not security.verify_password(request.form.get("current_password", ""), admin["password_hash"]):  # 再次输入当前管理员密码才能操作密钥
            error = "当前密码不正确"  # 告知用户身份验证未通过
        elif os.getenv(setting):  # 检查密钥是否已由环境变量提供
            error = "当前 API Key 由环境变量或 .env 管理。"  # 提示到原配置来源修改
        elif deleting:  # 处理删除本地密钥的请求
            if request.form.get("confirm_delete") != selected:  # 确认按钮提交的厂商必须与所选厂商一致
                abort(400)  # 不一致就拒绝，避免误删
            try:  # 尝试删除指定厂商的本地配置
                config.delete_provider_key(selected)  # 从保存的本地设置中移除这把密钥
            except (OSError, ValueError, TypeError):  # 处理读写或配置内容错误
                error = "删除失败，请检查本机配置和文件权限。"  # 提醒检查配置和文件访问权限
            else:  # 删除完成时记录一次性提示
                session["key_notice"] = [selected, "deleted"]  # 只保存厂商名和删除结果
                return redirect(url_for("admin.api_keys", _anchor=selected))  # 跳回对应厂商，刷新页面不会重复提交
        elif not re.fullmatch(r"[!-~]{12,512}", key):  # 密钥只接受十二到五百一十二个可见 ASCII 字符
            error = "请填写完整的 API Key，不含空格或换行。"  # 提醒用户检查密钥是否完整
        else:  # 校验通过后处理新增或修改
            try:  # 尝试将密钥写入本地配置
                config.save_local_settings({setting: key})  # 只更新所选厂商的配置项
            except (OSError, ValueError, TypeError):  # 处理本机读写或配置错误
                error = "密钥保存失败，请检查本机加密配置和文件权限。"  # 提示检查加密配置和文件权限
            else:  # 保存成功才显示完成提示
                session["key_notice"] = [selected, "saved"]  # 提示只带厂商名和保存状态
                return redirect(url_for("admin.api_keys", _anchor=selected))  # 回到刚操作过的厂商位置
    rows = [  # 按厂商整理页面要显示的内容
        dict(id=p, label=label, portal=portal, bound=bool(config.provider_key(p)),  # 只传名称、网址和是否已配置，不把密钥传给页面
             managed=bool(os.getenv(config.PROVIDER_KEYS[p])),  # 标明是否由环境变量管理
             models=[m["label"] for m in MODELS if m["provider"] == p])  # 筛出这家厂商的模型名称
        for p, (label, portal) in KEY_PORTALS.items()  # 按上方厂商清单逐项整理
    ]  # 厂商列表整理完成
    return render_template("api_keys.html", **_ctx(active="api_keys", rows=rows,  # 渲染密钥设置页并高亮菜单
                           selected=selected, deleting=deleting,  # 告诉模板当前编辑的厂商以及是否在确认删除
                           key_notice=session.pop("key_notice", None), error=error))  # 读取并清除上次操作提示，同时传入本次错误


@bp.route("/settings", methods=["GET", "POST"])  # 查看或提交发件邮箱和管理员账号设置
@admin_required  # 只有管理员能进入设置页
@limiter.limit("6 per minute", methods=["POST"])  # 每分钟最多提交六次设置修改
def settings_page():  # 处理后台账号和邮件设置
    admin = db.get_admin_by_id(session.get("admin_id", 0))  # 按登录状态里的编号查管理员
    if not admin:  # 账号已经不存在时
        return redirect(url_for("admin.logout"))  # 跳转到后台退出地址
    error = ""  # 默认没有需要展示的错误
    action = request.form.get("action") if request.method == "POST" else request.args.get("edit")  # 提交时看表单动作，打开页面时看要编辑的项目
    if action == "api_key":  # 兼容原来的密钥设置入口
        return api_keys()  # 交给独立的密钥页面处理
    if request.method == "POST":  # 只有表单提交才会修改配置
        if not _csrf_ok():  # 核对当前会话的防伪令牌
            abort(403)  # 令牌无效就拒绝修改
        current = request.form.get("current_password", "")  # 读取当前密码用于二次验证
        username = request.form.get("username", "").strip()  # 管理员名称去掉首尾空白
        new_password = request.form.get("new_password", "")  # 读取可能留空的新密码
        confirm = request.form.get("confirm_password", "")  # 取第二遍密码供比对
        if not security.verify_password(current, admin["password_hash"]):  # 先用当前密码核实身份
            error = "当前密码不正确"  # 当前密码不对时停止后续处理
        elif action == "smtp":  # 发件邮箱设置单独处理
            if not request.is_secure and _client_ip() not in ("127.0.0.1", "::1"):  # 非加密连接只允许从指定回环地址绑定
                abort(403)  # 其他来源不允许提交授权码
            address = request.form.get("smtp_user", "").strip().lower()  # 去掉邮箱两侧空白并转为小写
            password = request.form.get("smtp_password", "").strip()  # 读取发件邮箱的 SMTP 授权码
            if not re.fullmatch(r"[a-z0-9._+-]{1,64}@qq\.com", address) or not password:  # 核对 QQ 邮箱格式，同时要求授权码非空
                error = "请填写完整的 QQ 邮箱地址和授权码"  # 提醒管理员补齐邮箱和授权码
            else:  # 两项资料齐全再尝试绑定
                bound, error = mailer.bind_qq(address, password)  # 验证发件邮箱并取回绑定结果和失败原因
                if bound:  # 发件邮箱绑定成功时
                    return redirect(url_for("admin.settings_page", smtp="ok"))  # 回到设置页显示验证成功提示
        elif not re.match(r"^[A-Za-z0-9_一-龥]{3,30}$", username):  # 限制用户名长度和允许的字符
            error = "用户名需 3-30 位，支持中英文、数字、下划线"  # 告诉管理员可以使用哪些字符
        elif new_password and len(new_password) < 8:  # 只在设置新密码时检查最低长度
            error = "新密码至少 8 位"  # 提示新密码至少八个字符
        elif new_password and new_password != confirm:  # 改密时比对两次输入
            error = "两次输入的新密码不一致"  # 提醒重新核对密码
        elif username != admin["username"] and db.get_admin(username):  # 只有更换登录名时才检查是否重名
            error = "该用户名已被占用"  # 避免使用其他管理员的名字
        else:  # 以上校验都通过后再保存
            db.update_admin(  # 更新当前管理员的登录资料
                admin["id"], username,  # 按原编号保存提交的用户名
                security.hash_password(new_password) if new_password else admin["password_hash"],  # 填了新密码就重新计算哈希，留空则保留原值
            )  # 管理员资料更新完成
            _begin_admin(session, admin["id"], username, revoke_all=True)  # 让旧登录失效，为当前浏览器重新建立登录
            db.add_admin_log(username, "update_admin_account", username,  # 把账号设置修改记入管理员日志
                             "修改用户名" + ("并更新密码" if new_password else ""), _client_ip())  # 只说明是否同时改密，不记录密码内容
            return redirect(url_for("admin.settings_page", ok="1"))  # 保存后回到设置页显示成功提示
    return render_template(  # 首次打开或出错时显示设置页
        "settings.html", **_ctx(active="settings", admin=admin, error=error,  # 传入管理员资料和需要提示的错误
                                smtp_user=config.SMTP_USER if mailer.configured() else "",  # 仅在邮件配置就绪时展示发件地址
                                smtp_ok=request.args.get("smtp") == "ok" and mailer.configured(),  # 绑定成功的标记和实际邮件配置必须同时满足
                                editing=action,  # 让模板展开正在修改的设置
                                ok=request.args.get("ok") == "1"),  # 按回跳参数决定是否显示账号更新提示
    )  # 返回设置页面


@bp.route("/versions", methods=["GET", "POST"])  # 查看版本历史和提交新版本共用这个地址
@admin_required  # 版本发布需要管理员权限
def versions():  # 处理发行版信息和新版本发布
    if request.method == "POST" and not _csrf_ok():  # 提交发布表单时必须核对防伪令牌
        abort(403)  # 校验失败就拒绝发布
    sync_build_history()  # 把已有构建清单同步到版本历史
    release = current_release()  # 先取当前生效的发行版
    notice = ""  # 默认没有发布结果提示
    if request.method == "POST":  # 收到提交后才尝试发布
        version = request.form.get("version", "").strip()  # 读取要发布的版本号
        url = request.form.get("download_url", "").strip()  # 取得安装包下载地址
        sha256 = request.form.get("sha256", "").strip()  # 读取提交的安装包校验值
        notes = request.form.get("notes", "").strip()[:2000]  # 更新说明最多保留两千个字符
        local = local_release() or {}  # 读取本站安装包资料，没有时用空字典
        if not version_number(version) or not valid_download(url):  # 先校验版本号格式和下载地址
            notice = "请填写有效的数字版本号和 HTTP 或 HTTPS 下载地址"  # 提示填写符合要求的版本和链接
        elif release and version_number(version) < version_number(release["version"]):  # 按数字比较，防止发布比当前更旧的版本
            notice = "版本号低于当前发行版，未发布"  # 提示本次发布未生效
        elif uses_local_setup(url) and version != local.get("version"):  # 使用本站地址时还要核对安装包版本
            notice = "版本号与官网安装包不一致，请先构建对应版本"  # 提醒先构建与版本号对应的安装包
        elif not uses_local_setup(url) and not re.fullmatch(r"[a-fA-F0-9]{64}", sha256):  # 外部安装包的校验值必须是六十四个十六进制字符
            notice = "外部安装包必须填写 64 位 SHA-256 校验值"  # 提示补齐外部安装包的校验值
        else:  # 资料检查通过后才发布
            if uses_local_setup(url):  # 本站安装包可直接读取本地校验值
                sha256 = local.get("sha256") or sha256  # 优先使用本地构建记录，缺失时沿用提交值
            db.upsert_version(version, version, url, sha256, notes)  # 把发布版本也设为最低允许版本
            db.add_admin_log(session.get("admin_name", ""), "publish_version", version,  # 记下谁发布了哪个版本
                             f"min={version} url={url}", _client_ip())  # 在日志里保留最低版本、下载地址和来源地址
            notice = f"已发布版本 {version}，低于最新发行版的客户端必须更新"  # 提醒管理员旧客户端必须更新
            release = current_release()  # 发布后重新读取当前生效的版本
    versions = sorted(db.list_versions(), key=lambda v: version_number(v["version"]) or (),  # 按版本号的各段数字排序，无法解析的用空元组
                      reverse=True)  # 让较新的版本排在前面
    # 表格和客户端使用相同的生效规则，包括同版本官网包覆盖外部链接的情况。
    for row in versions:  # 逐条核对历史记录
        if release and row["version"] == release["version"]:  # 定位当前实际生效的版本
            row.update(download_url=release["download_url"], min_version=release["version"])  # 用生效版本的下载地址和版本要求更新展示内容
    return render_template("versions.html",  # 使用版本管理模板
                           **_ctx(active="versions", versions=versions, notice=notice,  # 传入排序后的历史记录和本次发布结果
                                  release=release))  # 单独提供当前生效的发行版
