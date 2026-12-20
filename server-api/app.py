"""ai-agent 核心服务：登录校验 / 卡密 / 版本 / 后台 API。

启动：python app.py
首次：python setup_secrets.py --init && python setup_secrets.py --init-db
"""  # 第一次启动前先准备本机配置和数据库

# 服务入口：注册官网、账号、后台和 API 蓝图，统一处理安全响应头及错误页面。

# 与客户端一致：忽略不可写的 SSLKEYLOGFILE，避免 urllib3 构造 SSLContext 时崩溃
import os as _os  # 检查 TLS 调试日志能不能写入

_keylog = _os.environ.get("SSLKEYLOGFILE")  # 取出系统指定的 TLS 调试日志位置
if _keylog:  # 设置了这个路径才需要检查
    try:  # 试着用当前权限打开文件
        with open(_keylog, "ab"):  # 用追加方式检查，保留已有内容
            pass  # 能打开就够了，不写入任何数据
    except OSError:  # 路径不存在或没有写入权限
        _os.environ.pop("SSLKEYLOGFILE", None)  # 只让本次进程忽略这个设置

import logging  # 记录运行情况和异常
import time  # 读取时间或控制等待间隔
from logging.handlers import RotatingFileHandler  # 日志写满后换文件，保留最近几份
from pathlib import Path  # 用 Path 拼接和检查文件路径

from flask import (Flask, abort, jsonify, redirect, render_template,  # 使用 Flask 处理网页和接口请求
                   request, send_from_directory, url_for)  # 读取请求、发送文件和生成页面链接

import config  # 读取服务端配置
import db  # 通过数据库模块查询和保存记录
from releases import sync_build_history  # 把构建过的版本补录到后台
from extensions import limiter  # 引入请求频率限制
from security import sign_envelope  # 给客户端收到的接口错误消息签名

BASE_DIR = Path(__file__).resolve().parent  # 以当前文件定位服务端目录
LOG_DIR = BASE_DIR / "logs"  # 把运行日志集中放在这里
LOG_DIR.mkdir(exist_ok=True)  # 第一次启动时创建日志目录

# ---------------------------------------------------------------------------
# 日志
# ---------------------------------------------------------------------------
logger = logging.getLogger("ai-agent")  # 服务各处按同一个名字记录日志
logger.setLevel(logging.INFO)  # 一般信息、警告和错误都会记下来
if not logger.handlers:  # 避免重复加载时同一条日志写好几次
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")  # 每条记录都带上时间和级别
    fh = RotatingFileHandler(LOG_DIR / "server.log", maxBytes=5 * 1024 * 1024,  # 单个日志文件约 5 MB 就换新文件
                             backupCount=3, encoding="utf-8")  # 保留最近三份备份，支持中文
    fh.setFormatter(fmt)  # 给日志文件套上统一格式
    sh = logging.StreamHandler()  # 控制台也要看得到运行情况
    sh.setFormatter(fmt)  # 屏幕和文件按同样的格式显示
    logger.addHandler(fh)  # 启用文件记录
    logger.addHandler(sh)  # 同步输出到控制台
    logging.getLogger("werkzeug").setLevel(logging.WARNING)  # 减少日常访问记录，只留警告和错误


def create_app() -> Flask:  # 把各个页面、接口和设置装到同一个应用里
    app = Flask(  # 创建 Flask 应用
        __name__,  # 通过当前模块定位应用
        template_folder=str(config.ROOT_DIR / "web-auth" / "templates"),  # 默认从账号站点取页面模板
        static_folder=str(config.ROOT_DIR / "web-auth" / "static"),  # 登录页的样式和脚本放在这里
        static_url_path="/auth-static",  # 给账号站点的资源单独留个访问前缀
    )  # 应用的基础目录已经确定
    app.config.update(  # 集中配置请求大小和登录会话
        SECRET_KEY=config.FLASK_SECRET_KEY,  # 用服务端密钥给会话 Cookie 签名
        MAX_CONTENT_LENGTH=1024 * 1024,  # 单次请求正文最多 1 MB
        SESSION_COOKIE_HTTPONLY=True,  # 禁止网页脚本直接读取会话 Cookie
        SESSION_COOKIE_SAMESITE="Lax",  # 限制跨站请求携带登录信息
        SESSION_COOKIE_SECURE=False,  # 局域网 HTTP 阶段；上公网配置 HTTPS 后改为 True
        PERMANENT_SESSION_LIFETIME=7 * 86400,  # 持久会话保留七天
        JSON_AS_ASCII=False,  # 希望 JSON 里的中文直接显示
    )  # 这些配置在注册路由前生效
    limiter.init_app(app)  # 让各个接口的访问次数限制开始工作

    from routes.admin import bp as admin_bp  # 管理后台的页面和操作
    from routes.api import bp as api_bp  # 桌面客户端使用的接口
    from routes.landing import bp as landing_bp  # 官网展示和下载页面
    from routes.web_auth import bp as auth_bp  # 浏览器里的登录和账号管理

    app.register_blueprint(landing_bp)  # 接入官网入口
    app.register_blueprint(auth_bp)  # 接入注册、登录和账号页
    app.register_blueprint(admin_bp)  # 接入管理后台
    app.register_blueprint(api_bp)  # 接入客户端接口

    # ------------------------------------------------------------------
    # 安全响应头
    # ------------------------------------------------------------------
    @app.after_request  # 每个请求处理完都经过这里
    def security_headers(resp):  # 返回浏览器前补齐安全设置
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")  # 要求按声明的文件类型处理内容
        resp.headers.setdefault("X-Frame-Options", "DENY")  # 不允许其他页面把本站嵌进框架
        # 后台同源表单需要保留 Origin，跨站请求仍不发送来源信息。
        resp.headers.setdefault("Referrer-Policy", "same-origin" if request.blueprint == "admin" else "no-referrer")  # 后台仅对同源请求保留来源，其他页面不发送来源
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")  # 页面不用摄像头、麦克风和定位
        scripts = "'self'" if request.blueprint == "admin" else "'self' 'unsafe-inline'"  # 后台只加载本站脚本，其他页面还要运行内嵌脚本
        resp.headers.setdefault(  # 没有单独设置时使用下面的规则
            "Content-Security-Policy",  # 告诉浏览器哪些资源可以加载
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "  # 默认只用本站资源，图片和样式有例外
            f"script-src {scripts}; connect-src 'self'; frame-ancestors 'none'; "  # 限制脚本和网络连接，禁止页面被嵌入
            "base-uri 'none'; object-src 'none'; form-action 'self'",  # 禁止重设基址和加载插件，表单只提交到本站
        )  # 几段规则合成一个响应头
        if request.path.startswith(("/login", "/register", "/account", "/admin", "/api/")):  # 登录、账号、后台和接口可能包含敏感数据
            resp.headers["Cache-Control"] = "no-store"  # 要求浏览器和中间缓存都不要存副本
        return resp  # 把补好响应头的结果发回去

    # ------------------------------------------------------------------
    # 页面
    # ------------------------------------------------------------------
    @app.get("/download/<path:filename>")  # 下载链接里的最后一段是文件名
    def download(filename):  # 按文件名提供正式发布的文件
        # 发布目录中的临时文件、备份和其他文件不对外提供。
        if filename not in {"YvxinAgent-Setup.exe", "YvxinAgent-Uninstall.exe", "SHA256SUMS.txt", "release.json"}:  # 只开放安装包、卸载器和两份清单
            abort(404)  # 其他名字统一按不存在处理
        dist = config.ROOT_DIR / "installer" / "dist"  # 定位打包脚本的正式输出目录
        target = (dist / filename).resolve()  # 解析文件实际位置，避免绕到目录外
        if not target.is_relative_to(dist.resolve()):  # 检查文件有没有离开发布目录
            abort(404)  # 拒绝访问目录外的内容
        if not target.is_file():  # 路径不存在或指向的不是文件
            # 常见原因：还没执行 installer/build.py，或构建产物被杀软误删。
            # 记一条日志，便于排查"页面有按钮但下载 404"。
            app.logger.warning("下载文件不存在：%s", target)  # 在日志里留下缺失文件的具体位置
            abort(404)  # 通知下载方文件不存在
        return send_from_directory(str(dist), filename, as_attachment=True)  # 让浏览器把它作为附件保存

    @app.get("/health")  # 给部署检查留一个固定网址
    def health():  # 确认服务能正常回答请求
        return jsonify(status="ok", time=int(time.time()))  # 返回运行状态和服务器当前时间

    @app.get("/favicon.ico")  # 浏览器会自动访问这个地址
    def favicon():  # 提供标签页上的小图标
        icon = config.ROOT_DIR / "app_icon.ico"  # 优先找项目根目录里的图标
        if not icon.exists():  # 根目录没有时再找备用位置
            icon = config.ROOT_DIR / "assets" / "app_icon.ico"  # 兼容旧的资源目录
        return send_from_directory(str(icon.parent), icon.name)  # 把图标文件直接发回浏览器

    # ------------------------------------------------------------------
    # 错误
    # ------------------------------------------------------------------
    def _is_api() -> bool:  # 区分程序调用和普通网页访问
        return request.path.startswith("/api/")  # 接口错误要用 JSON 格式返回

    @app.errorhandler(403)  # 接收无权访问的请求
    def forbidden(_e):  # 根据访问方式说明拒绝原因
        if _is_api():  # 客户端需要可验签的答复
            return jsonify(sign_envelope({"ok": False, "code": "forbidden",  # 给权限错误附上固定代号
                                          "message": "没有访问权限", "ts": int(time.time())})), 403  # 带上时间和 403 状态
        return render_template("error.html", message="没有访问权限"), 403  # 操作被拒绝，显示错误提示页

    @app.errorhandler(404)  # 处理没有对应资源的地址
    def not_found(_e):  # 不同入口找不到内容时给不同提示
        # 隐藏后台及脱离桌面授权流程的入口，不回显登录查询参数。
        if request.path.split("/", 2)[1] in {"admin", "login", "register"}:  # 后台和登录入口不透露额外细节
            return render_template("plain_not_found.html", path=request.path), 404  # 只回显路径，省去查询参数
        if _is_api():  # 桌面端接口单独处理
            return jsonify(sign_envelope({"ok": False, "code": "not_found",  # 给接口不存在的消息签名
                                          "message": "接口不存在", "ts": int(time.time())})), 404  # 带上服务器时间和 404 状态
        # 下载请求不能重定向：文件不存在时若跳回首页，浏览器会把首页 HTML
        # 当成下载结果，用户看到的现象就是"点下载又跳回首页"（来回打转）。
        # 这里直接给出明确的 404 提示，方便定位"安装包没构建/被杀软删了"。
        if request.path.startswith("/download/"):  # 用户点的是下载链接
            return render_template(  # 直接给出下载失败的页面
                "error.html",  # 使用通用错误页
                message="安装包不存在或尚未构建，请联系客服或稍后重试",  # 说明安装包可能还没生成
            ), 404  # 保留文件不存在的状态码
        if (request.method == "GET" and ".." not in request.path.split("/")  # 普通浏览请求还要排除向上跳目录的路径
                and not request.path.startswith(("/admin", "/login", "/register"))):  # 后台、登录和注册入口不能这样跳转
            return redirect(url_for("landing.home"))  # 其他普通页面找不到时引导回官网
        return render_template("error.html", message="页面不存在"), 404  # 其他无效地址保留 404 提示

    @app.errorhandler(429)  # 处理请求超过次数限制的情况
    def rate_limited(_e):  # 提示等一会儿再试
        if _is_api():  # 接口需要结构化的错误
            return jsonify(sign_envelope({"ok": False, "code": "rate_limited",  # 让客户端能识别出触发了限流
                                          "message": "请求过于频繁，请稍后再试",  # 给用户一条可读的提示
                                          "ts": int(time.time())})), 429  # 标明出错时间和 429 状态
        return render_template("error.html", message="请求过于频繁，请稍后再试"), 429  # 用网页告诉访客稍等再试

    @app.errorhandler(500)  # 接住服务端未处理的错误
    def internal_error(exc):  # 统一处理内部异常
        logger.exception("server error: %s", exc)  # 详细调用过程只写进日志
        if _is_api():  # 桌面端按接口格式接收错误
            return jsonify(sign_envelope({"ok": False, "code": "server_error",  # 签名后返回统一错误代号
                                          "message": "服务器内部错误", "ts": int(time.time())})), 500  # 不把内部异常细节发给客户端
        return render_template("error.html", message="服务器内部错误"), 500  # 浏览器只显示通用出错提示

    # 启动自检：数据库可用
    try:  # 启动时先试一下数据库
        db.count_accounts()  # 查一次账号数量，确认能访问数据
        db.ensure_card_schema()  # 检查卡密相关表结构
        db.ensure_login_pages()  # 补齐网页登录状态表
        db.ensure_admin_sessions()  # 检查后台会话表
        db.ensure_admin(config.ADMIN_USERNAME, config.ADMIN_PASSWORD_HASH)  # 按初始配置确保有管理账号
        sync_build_history()  # 补录本机已经打包的版本
    except Exception as exc:  # pragma: no cover  # 初始化未完成时记下原因，保留启动日志
        logger.warning("数据库连接失败：%s（请先运行 setup_secrets.py --init-db）", exc)  # 写入失败原因和初始化数据库的提示

    logger.info("ai-agent server 启动配置加载完成：%s:%s", config.HOST, config.PORT)  # 启动日志里记下监听地址和端口
    return app  # 把配好的应用交给服务器


app = create_app()  # 外部服务器导入这个模块就能拿到应用

if __name__ == "__main__":  # 直接运行这个文件时才启动
    if _os.name == "nt":  # Windows 上需要单独处理端口占用
        import socket  # 用系统的套接字选项控制端口
        from werkzeug.serving import ThreadedWSGIServer  # 在 Werkzeug 多线程服务上调整绑定方式

        class LocalServer(ThreadedWSGIServer):  # 让当前进程独占监听地址
            # Windows 上复用同一监听地址会让请求仍然进入旧进程。
            allow_reuse_address = False  # 禁止重复使用同一个地址

            def server_bind(self):  # 在实际监听前设置端口选项
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)  # 要求 Windows 独占该地址和端口
                super().server_bind()  # 再用原有流程完成绑定

        with LocalServer(config.HOST, config.PORT, app) as server:  # 按配置启动服务，退出时关闭监听
            server.serve_forever()  # 持续处理新请求
    else:  # 其他系统使用 Flask 自带的启动方式
        app.run(host=config.HOST, port=config.PORT, debug=False, threaded=True)  # 启用多线程，关闭调试模式
