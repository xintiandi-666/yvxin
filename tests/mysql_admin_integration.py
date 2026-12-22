"""手动集成测试。使用随机新建的隔离 MySQL 库，要求有建库权限。"""  # 用独立的 MySQL 库验证后台操作
import json  # 读写 JSON 数据
import secrets  # 生成随机的测试标识
import sys  # 访问 Python 的运行参数和模块路径
import tempfile  # 把测试文件放在临时目录
import unittest  # 使用标准库的测试用例和断言
from concurrent.futures import ThreadPoolExecutor  # 并行提交请求，检查同时操作的结果
from datetime import datetime, timedelta  # 计算授权期限和时间差
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import patch  # 临时替换被测代码的依赖

from flask import Flask  # 创建测试用的 Flask 应用

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server-api"))  # 从测试目录回到项目根目录，加载服务端模块
import db  # 调用服务端的数据库操作
import releases  # 读取和同步版本记录
from routes import admin, api, web_auth, landing  # 加载后台、客户端、账号和官网路由
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "client"))  # 从项目里的客户端目录导入模块
from app.api import _verify_envelope  # 用客户端的验签函数检查响应


class AdminIntegration(unittest.TestCase):  # 把涉及真实事务的检查放在一起
    def setUp(self):  # 每次用例从独立的测试环境开始
        # 每个用例独占一个临时库，避免其他用例留下的卡密或审计日志影响断言。
        name = "yvxin_test_" + secrets.token_hex(10)  # 随机命名，避免碰到已有数据库
        conn = db._connect(with_database=False)  # 先连接 MySQL 实例，不指定数据库
        self.addCleanup(conn.close)  # 用例结束时自动清理conn
        cur = conn.cursor()  # 从测试连接取得执行建库语句的游标
        self.addCleanup(cur.close)  # 用例结束时自动清理cur
        # 只有 CREATE 成功后才注册清理，绝不复用已有库。
        cur.execute(f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4")  # 给本次用例单独创建数据库
        self.addCleanup(cur.execute, f"DROP DATABASE `{name}`")  # 用例结束时自动清理cur
        self.enterContext(patch.dict(db.config.DB_CONFIG, database=name))  # 用临时设置代替真实环境
        db.init_schema()  # 创建所需表结构
        db.ensure_admin("tester", "mock")  # 准备一个后台测试账号

    def test_admin_persistence(self):  # 检查服务重启和改密码后登录态是否正确
        def browser():  # 每次调用都创建一套新的应用和浏览器
            app = Flask(__name__)  # 创建独立的测试应用
            app.secret_key = "session-restart-test"  # 重启前后使用同一把会话密钥
            app.config.update(TESTING=True, PERMANENT_SESSION_LIFETIME=7 * 86400)  # 将持久会话期限设成七天
            app.register_blueprint(admin.bp)  # 接入后台路由
            app.register_blueprint(landing.bp)  # 接入官网路由
            return app.test_client()  # 返回可以访问后台的测试浏览器

        client = browser()  # 模拟服务重启前的浏览器
        with client.session_transaction() as state:  # 先为它建立后台会话
            admin._begin_admin(state, 1, "tester")  # 把会话设为测试管理员已登录
            sid_hash = admin._sid_hash(state["admin_sid"])  # 计算数据库里对应的会话标识
        cookie = client.get_cookie("session")  # 取出浏览器保存的会话 Cookie
        self.assertIsNotNone(cookie.expires)  # 确认关掉浏览器后也能保留
        with db.cursor(commit=True) as cur:  # 直接调整数据库中的会话期限
            cur.execute("UPDATE admin_sessions SET expires_at=NOW()+INTERVAL 1 HOUR WHERE sid_hash=%s", (sid_hash,))  # 把有效期缩短到只剩一小时
        db.ensure_admin_sessions()  # 模拟服务启动时检查会话表
        restarted = browser()  # 创建重启后的应用
        restarted.set_cookie("session", cookie.value)  # 让新应用收到原来的 Cookie
        self.assertEqual(restarted.get("/admin/model-logs").status_code, 200)  # 原会话应该仍能查看模型日志
        with db.cursor(commit=True) as cur:  # 读取续期结果，再模拟超时
            cur.execute("SELECT expires_at>NOW()+INTERVAL 6 DAY AS renewed FROM admin_sessions WHERE sid_hash=%s", (sid_hash,))  # 检查访问一次后是否又能用六天以上
            self.assertEqual(cur.fetchone()["renewed"], 1)  # 确认续期已写入数据库
            cur.execute("UPDATE admin_sessions SET expires_at=NOW()-INTERVAL 1 SECOND WHERE sid_hash=%s", (sid_hash,))  # 把会话改成一秒前到期
        self.assertEqual(client.get("/admin/").location, "/admin/login")  # 过期后应回到登录页
        with restarted.session_transaction() as state:  # 在重启后的应用中重新登录
            admin._begin_admin(state, 1, "tester")  # 把会话设为测试管理员已登录
        db.update_admin(1, "tester", "new-test-hash")  # 更换管理员密码摘要
        self.assertEqual(restarted.get("/admin/").location, "/admin/login")  # 改密后先前的会话也应该失效

    def test_delete(self):  # 检查删账号时会清理什么、保留什么
        app = Flask(__name__)  # 创建独立的测试应用
        app.secret_key = "test"  # 用固定的测试密钥签名会话
        app.testing = True  # 把服务端异常直接交给测试处理
        app.register_blueprint(admin.bp)  # 接入后台路由
        client = app.test_client()  # 模拟后台浏览器
        email = "test@example.invalid"  # 准备待删账号的测试邮箱
        uid = db.create_account(email, "test")  # 创建要删除的用户
        other = db.create_account("other@example.invalid", "test")  # 另建一个用户检查有没有误删
        db.create_session("other", other, "web", "access", 600)  # 给另一个用户保留一份有效会话
        db.create_session("one", uid, "web", "access", 600)  # 给待删用户也创建会话
        db.upsert_device(uid, "dev", "name")  # 登记待删用户的设备
        db.desktop_poll("dev", "challenge", "ip")  # 模拟设备正在等待登录
        self.assertTrue(db.create_ticket(uid, "dev", "challenge", "ip"))  # 确认已为设备生成票据
        db.report_login_page("dev", "challenge", "ab" * 16, "open")  # 登记登录页为打开状态
        db.record_login_attempt("ip", email, False)  # 留下一条登录失败记录
        db.create_pending_registration(email, "name", "test")  # 准备该邮箱的待验证注册信息
        code_id, _ = db.issue_email_code(email, "login")  # 生成登录验证码并记下编号
        for _ in range(db.config.EMAIL_CODE_MAX_ATTEMPTS):  # 把验证次数用到上限
            db.bump_email_code_attempts(code_id)  # 每轮记一次尝试
        self.assertFalse(db.consume_email_code(code_id))  # 次数耗尽后验证码不能再用
        db.add_model_log(uid, "card", "test", "ok")  # 留下一条模型调用记录
        code = db.create_cards("day", 1, 1, "tester")[0]  # 创建一张日卡
        self.assertTrue(db.redeem_card(code, uid)["ok"])  # 为待删用户兑换日卡
        db.ban_account(uid, 1, "test")  # 将测试账号设为封禁状态
        self.assertIsNone(db.get_email_code(email, "login"))  # 封禁后不能再查到登录验证码
        self.assertIsNone(db.issue_email_code(email, "login"))  # 也不能再给这个账号发码
        db.add_admin_log("tester", "ban_account", email, "sensitive", "ip", account_id=uid)  # 留一条带有敏感信息的管理日志
        url = f"/admin/accounts/{uid}/delete"  # 拼出该用户的后台删除地址
        with client.session_transaction() as s:  # 打开管理员会话
            admin._begin_admin(s, 1, "tester")  # 模拟管理员登录
            s["csrf_token"] = "test"  # 预设正确的表单防伪令牌
        self.assertEqual(client.post(url).status_code, 403)  # 没附令牌的删除请求必须被拒绝
        # 模拟在清理中途失败，确认关联表没有部分提交。
        with patch.object(db, "_redact_account_logs", side_effect=RuntimeError):  # 故意让日志脱敏这一步抛错
            with self.assertRaises(RuntimeError):  # 确认错误会传给调用方
                db.delete_account(uid, operator="tester")  # 试着删除这个用户
        self.assertIsNotNone(db.get_account(uid))  # 失败后账号应该仍在
        self.assertIsNotNone(db.get_pending_registration(email))  # 相关的注册记录也应回滚
        self.assertEqual(client.post(url, data={"csrf_token": "test"}).status_code, 302)  # 带上正确令牌重新删除，应成功跳转
        self.assertFalse(db.delete_account(uid))  # 再删一次应报告账号不存在
        self.assertIsNone(db.get_account(uid))  # 确认账号记录已被清掉
        self.assertTrue(db.session_valid("other", other, "web"))  # 另一个用户的会话不能受影响
        self.assertEqual(db.login_page_state("dev", "challenge"), "unknown")  # 设备登录页的状态也应清除
        db.add_model_log(uid, "card", "test", "ok")  # 模拟账号删除后才到达的模型日志
        with db.cursor() as c:  # 直接从数据库逐表核对
            for table in ("devices", "sessions", "login_tickets", "ban_records", "licenses",  # 先查按账号编号关联的几张表
                          "model_logs", "audit_events"):  # 也检查模型和审计日志
                c.execute(f"SELECT * FROM {table} WHERE account_id=%s", (uid,))  # 只找待删账号的数据
                self.assertEqual(c.fetchall(), [], table)  # 有残留就报告对应表名
            for table in ("email_codes", "pending_registrations", "login_attempts"):  # 再查按邮箱关联的三张表
                c.execute(f"SELECT * FROM {table} WHERE email=%s", (email,))  # 按刚删除的邮箱查找记录
                self.assertEqual(c.fetchall(), [], table)  # 确认没有遗留邮箱信息
            c.execute("SELECT status, used_by, used_at FROM license_cards")  # 查出原卡密的兑换状态
            self.assertEqual(c.fetchone(), dict(status="used", used_by=None, used_at=None))  # 保留已用状态，去掉兑换人和时间
        self.assertFalse(db.redeem_card(code, other)["ok"])  # 删除账号也不能让卡密重新可用
        logs = db.list_admin_logs()  # 读取脱敏后的后台日志
        self.assertEqual([r["action"] for r in logs], ["delete_account", "ban_account"])  # 操作类型和时间顺序应该保留
        for row in logs:  # 逐条核对日志中可识别用户的字段
            self.assertEqual(row["target"], db.REMOVED_TARGET)  # 账号名称应换成已删除标识
            self.assertIsNone(row["detail"])  # 操作详情应清空
            self.assertIsNone(row["ip"])  # 来源地址也应清空
        # 旧删除日志与同邮箱重新注册之间的分界。
        with db.cursor(commit=True) as c:  # 手动补一条旧格式的日志
            c.execute("INSERT INTO admin_logs(admin_name,action,target) VALUES ('system','account_deleted',%s)", (email,))  # 模拟按邮箱记录的历史删除事件
        new = db.create_account(email, "new")  # 再用同一个邮箱创建新用户
        db.add_admin_log("system", "register", email, "new", "ip", account_id=new)  # 写入新用户的注册记录
        self.assertEqual(db.redact_deleted_account_logs(), 1)  # 第一次只应清理一条旧记录
        self.assertEqual(db.redact_deleted_account_logs(), 0)  # 再次清理应找不到待处理记录
        self.assertEqual(db.list_admin_logs()[0]["target"], email)  # 新注册记录中的邮箱应当保留
        self.assertTrue(db.delete_account(new))  # 确认新账号也能正常注销
        self.assertEqual(db.list_admin_logs()[0]["action"], "account_deleted")  # 最新日志应记为账号注销

    def test_lan_login(self):  # 验证局域网登录以及登录后封卡的影响
        # 模拟两台不同的局域网主机，使用独立浏览器与桌面会话，不发送真实邮件。
        app = Flask(__name__)  # 创建独立的测试应用
        app.secret_key = "lan-test"  # 给这套浏览器会话设置签名密钥
        app.testing = True  # 把服务端异常直接交给测试处理
        for mod in (api, web_auth, landing, admin):  # 遍历这次测试要访问的四组路由
            app.register_blueprint(mod.bp)  # 将它们接到同一个应用上
        browser, desktop, manager = app.test_client(), app.test_client(), app.test_client()  # 网页、桌面和后台各有独立会话
        origin = "http://192.168.50.10:47821"  # 模拟服务端的内网地址
        options = dict(base_url=origin, environ_base={"REMOTE_ADDR": "192.168.50.11"})  # 让客户端从另一台内网主机访问
        device = dict(device_id="test-client", challenge="test-challenge")  # 固定本次登录的设备和随机串
        email = "lan@example.invalid"  # 指定局域网测试邮箱
        uid = db.create_account(email, "test")  # 创建用于登录的账号
        release = dict(version="1.2.3", download_url=releases.SETUP_PATH, sha256="a"*64)  # 准备一份可供查询的版本数据
        self.enterContext(patch.object(api, "current_release", return_value=release))  # 版本接口直接返回这份测试数据

        def signed(result):  # 解开签名响应并检查业务是否成功
            data = _verify_envelope(result.get_json())  # 用客户端逻辑核对签名
            self.assertTrue(data["ok"], data.get("code"))  # 有业务错误时显示错误码
            return data["data"]  # 把实际业务数据交给后续检查

        info = signed(desktop.get("/api/v1/version?current=1.2.3", **options))  # 模拟版本号相同的客户端检查更新
        self.assertFalse(info["force"])  # 版本相同就不应强制升级
        self.assertEqual(info["download_url"], origin + releases.SETUP_PATH)  # 下载链接应指向这台局域网服务器和端口
        def poll():  # 复用桌面端的轮询操作
            return signed(desktop.post("/api/v1/auth/poll", json=device,  # 用当前设备查询登录进度
                                       headers={"X-Device-Id": device["device_id"]}, **options))  # 在请求头里也带上设备标识

        self.assertFalse(poll()["ready"])  # 登录前应当还没有票据
        self.assertEqual(browser.get("/login", **options).status_code, 404)  # 缺少设备参数时不开放登录页
        self.assertEqual(browser.get("/register", query_string=device, **options).status_code, 200)  # 由正在轮询的设备打开注册页应成功
        self.assertEqual(browser.get("/register", query_string=device, base_url=origin,  # 把相同链接交给另一台主机尝试
                                     environ_base={"REMOTE_ADDR": "192.168.50.12"}).status_code, 404)  # 来源地址变了就应当找不到页面
        page = browser.get("/login", query_string=device, **options)  # 回到原主机打开登录页
        self.assertEqual(page.status_code, 200)  # 确认能正常显示表单
        with browser.session_transaction(**options) as session:  # 读取这个来源对应的浏览器会话
            csrf = session["csrf_token"]  # 拿出登录页生成的防伪令牌
        data = dict(device, csrf_token=csrf, state="test-state")  # 组装后续表单共用的字段
        status = browser.post("/login/page-status", data=dict(data, event="open", page_id="ab"*16), **options)  # 向服务端报告浏览器已打开登录页
        self.assertEqual(status.status_code, 204)  # 页面状态上报成功时无需返回正文
        self.assertEqual(poll()["page_state"], "open")  # 桌面端也应能看到页面已打开
        _, code = db.issue_email_code(email, "login")  # 为测试账号生成登录验证码
        result = browser.post("/login", data=dict(data, mode="code", email=email, code=code), **options)  # 从原浏览器提交验证码
        self.assertEqual(result.status_code, 302)  # 验证通过后应返回跳转
        self.assertTrue(result.location.startswith("/login/success"))  # 检查跳转目标是登录成功页
        self.assertEqual(browser.get(result.location, **options).status_code, 200)  # 成功页第一次可以打开
        self.assertEqual(browser.get(result.location, **options).status_code, 404)  # 同一成功链接不能再次使用
        self.assertEqual(browser.get("/login", query_string=device, **options).status_code, 404)  # 登录完成后原登录页应失效
        self.assertEqual(browser.post("/login/send-code", data=data, **options).status_code, 404)  # 也不能再借原页面发送验证码
        ticket = poll()["ticket"]  # 桌面端轮询取到票据
        self.assertTrue(ticket)  # 确认票据有内容
        headers = {"X-Device-Id": device["device_id"], "X-Client-Version": "1.2.3"}  # 准备设备和客户端版本请求头
        tokens = signed(desktop.post("/api/v1/auth/ticket", json=dict(device, ticket=ticket),  # 提交票据换取登录令牌
                                     headers=headers, **options))  # 沿用当前设备和局域网来源
        self.assertFalse(poll()["ready"])  # 已兑换的票据不能再次取到
        self.assertEqual(browser.get("/login", query_string=device, **options).status_code, 404)  # 票据用完后登录链接仍然失效
        headers["Authorization"] = "Bearer " + tokens["access_token"]  # 用访问令牌证明客户端身份
        me = signed(desktop.get("/api/v1/me", headers=headers, **options))  # 请求当前账号并校验签名
        self.assertEqual(me["account"]["email"], email)  # 应返回刚刚完成验证的邮箱
        self.assertIsNone(me["license"]["code_tail"])  # 没有绑定卡密时，个人信息里也没有尾号
        # 已登录状态下封禁，验证网页、签名授权、模型预检和实际代理均同步。
        app.config["TESTING"] = True  # 开启 Flask 测试模式
        code = db.create_cards("month", 30, 1, "tester")[0]  # 给后续封卡测试准备一张月卡
        card_id = db.list_cards()[0]["id"]  # 获取这张卡在后台的编号
        form = dict(csrf_token="csrf", action="ban", reason="异常使用 <test>")  # 封禁原因里放入尖括号，便于检查转义
        url = f"/admin/cards/{card_id}/ban"  # 定位这张卡的封禁接口
        with manager.session_transaction() as auth:  # 给管理员浏览器设置会话
            admin._begin_admin(auth, 1, "tester")  # 模拟已经通过后台认证
            auth["csrf_token"] = "csrf"  # 准备后台表单的防伪令牌
        self.assertEqual(manager.post(url).status_code, 403)  # 不带令牌的请求应被拒绝
        self.assertEqual(manager.post(url, data=dict(form, reason=" ")).status_code, 400)  # 只填空格不算有效的封禁理由
        self.assertEqual(manager.post(url, data=form).status_code, 302)  # 理由完整时应封卡成功并跳转
        self.assertIn(form["reason"], db.redeem_card(code, uid)["message"])  # 兑换失败时应该告诉用户原因
        self.assertEqual(manager.post(url, data=dict(form, action="unban")).status_code, 302)  # 在后台解除封禁
        self.assertTrue(db.redeem_card(code, uid)["ok"])  # 解封后应能正常兑换
        page = browser.get("/account", **options).text  # 读取“/account”的当前值
        self.assertIn("••••-" + code[-4:], page)  # 账号页只显示掩码和最后四位
        self.assertNotIn(code, page)  # 完整卡密不能出现在页面上
        self.assertEqual(manager.post(url, data=form).status_code, 302)  # 卡密兑换后再封一次
        self.assertIn("异常使用 &lt;test&gt;", manager.get("/admin/cards").text)  # 卡密列表要转义原因里的尖括号
        self.assertIn("异常使用 &lt;test&gt;", manager.get("/admin/licenses").text)  # 授权列表也要安全显示原因
        self.assertIn("异常使用 &lt;test&gt;", browser.get("/account", **options).text)  # 用户自己的账号页同样需要转义
        lic = signed(desktop.get("/api/v1/license", headers=headers, **options))  # 客户端重新获取带签名的授权
        self.assertEqual(lic["status"], "banned")  # 检查授权已标为封禁
        self.assertEqual(lic["code_tail"], code[-4:])  # 接口给出的尾号应和原卡密末四位一致
        self.assertNotIn(code, json.dumps(lic))  # 序列化后也不能带出完整卡密
        self.assertEqual(lic["card_providers"], [])  # 此时不能再使用卡密渠道
        self.assertEqual(lic["ban_reason"], form["reason"])  # 接口应保留未做网页转义的原始原因
        model = dict(model="deepseek-v4-pro", messages=[{"role":"user","content":"test"}])  # 准备一条简单的对话请求
        with patch.object(api.requests, "post") as upstream, patch.object(db.config, "UPSTREAM_API_KEY", "test"):  # 模拟上游接口和服务端密钥
            for endpoint in ("chat", "model/preflight"):  # 分别检查实际聊天和请求前的预检
                result = desktop.post("/api/v1/" + endpoint, json=model, headers=headers, **options)  # 用当前账号向两个接口发请求
                self.assertEqual(_verify_envelope(result.get_json())["code"], "card_banned")  # 两处都应明确报告卡密被封
            upstream.assert_not_called()  # 请求不该到达上游模型
            result = desktop.post("/api/v1/model/preflight", json=dict(model, has_api_key=True), headers=headers, **options)  # 再模拟用户提供了自己的密钥
            self.assertEqual(signed(result)["route"], "api_key")  # 此时仍可走个人密钥渠道
        headers["Authorization"] = "Bearer " + tokens["refresh_token"]  # 换用刷新令牌查询会话
        self.assertEqual(signed(desktop.get("/api/v1/auth/status?license=1", headers=headers, **options))["license"], lic)  # 会话接口返回的授权状态应当一致
        manager.post(url, data=dict(form, action="unban"))  # 管理员再次解除封禁
        self.assertEqual(db.license_payload(uid)["status"], "active")  # 已兑换的授权应恢复生效
        self.assertFalse(db.redeem_card(code, uid)["ok"])  # 已使用的卡依然不能重复兑换
        manager.post(url, data=form)  # 重新封掉原月卡
        new_card = db.create_cards("day", 1, 1, "tester")[0]  # 创建一张新的日卡
        self.assertTrue(db.redeem_card(new_card, uid)["ok"])  # 允许账号改用另一张可用的卡
        self.assertEqual(db.license_payload(uid)["days_left"], 1)  # 只应剩新卡提供的一天
        self.assertEqual(db.license_payload(uid)["code_tail"], new_card[-4:])  # 换卡后授权信息要显示新卡尾号
        self.assertIn("••••-" + new_card[-4:], browser.get("/account", **options).text)  # 账号页也要同步换成新尾号
        current = db.get_license(uid)  # 读取加时前的授权，作为比较起点
        url = f"/admin/cards/{current['card_id']}/extend"  # 准备给刚兑换的卡提交加时请求
        extension = dict(csrf_token="csrf", revision="used:1", days="30", q=new_card[-4:])  # 带上当前记录版本，申请给新卡增加 30 天
        page = manager.get("/admin/cards").text  # 读取“/admin/cards”的当前值
        self.assertIn(f'action="{url}"', page)  # 当前使用的卡应提供加时入口
        self.assertIn('name="revision" value="used:1"', page)  # 表单带上当前卡的状态和天数，方便识别重复提交
        self.assertNotIn(f'action="/admin/cards/{card_id}/extend"', page)  # 换下来的旧卡不能再加时
        for days in (1, 30, 365):  # 把日卡、月卡和年卡对应的时长都试一遍
            self.assertIn(f'name="days" value="{days}"', page)  # 逐个检查可选的加时天数
        result = manager.post(url, data=extension, follow_redirects=True)  # 提交一份测试表单，记下返回结果
        self.assertIn("已增加 30 天", result.text)  # 页面要告知这次增加了 30 天
        self.assertIn("31 天", result.text)  # 加上原有的一天，现在共剩 31 天
        updated = signed(desktop.get("/api/v1/auth/status?license=1", headers=headers, **options))["license"]  # 从桌面接口取回加时后的授权状态
        self.assertEqual(updated["days_left"], 31)  # 核对实际保存的剩余天数
        self.assertEqual(updated["code_tail"], new_card[-4:])  # 加时不应改变卡密尾号
        self.assertEqual(updated["expires_at"], (current["expires_at"] + timedelta(days=30)).isoformat(" "))  # 从原到期时间往后顺延
        self.assertIn(updated["expires_at"], browser.get("/account", **options).text)  # 账号页也要显示新的到期时间
        self.assertIn("31 天", manager.get("/admin/licenses").text)  # 后台授权列表同步显示剩余天数
        self.assertIn("本次未加时", manager.post(url, data=extension, follow_redirects=True).text)  # 再次提交同一份表单要提示未加时
        self.assertEqual(db.license_payload(uid), updated)  # 重复提交不能改变授权信息
        # 删除历史卡不动当前授权。删除当前卡后，客户端下次轮询立即清空授权和尾号。
        for target in (card_id, current["card_id"]):  # 同时覆盖正在使用的卡和其他卡
            card = next(row for row in db.list_cards() if row["id"] == target)  # 找到当前要操作的卡密记录
            path = f"/admin/cards/{target}/delete"  # 按目标卡编号拼出删除地址
            page = manager.get("/admin/cards").text  # 读取“/admin/cards”的当前值
            self.assertIn(f'action="{path}"', page)  # 每张卡的删除按钮都要指向它自己的地址
            self.assertIn(f'name="revision" value="{card["delete_revision"]}"', page)  # 删除时带上页面加载时的记录版本
            self.assertIn("剩余天数全部作废", page)  # 删除前要提醒管理员剩余天数会作废
            args = dict(csrf_token="csrf", revision=card["delete_revision"], confirm_tail=card["code_tail"])  # 用当前版本和卡密尾号组成删除表单
            response = manager.post(path, data=args, follow_redirects=True)  # 提交一份测试表单，记下返回结果
            self.assertIn(f"卡密 #{target}（尾号 {card['code_tail']}）已删除", response.text)  # 成功提示要写明删掉的是哪张卡
            self.assertNotIn(f'action="{path}"', response.text)  # 刷新后不应再看到这张卡的删除按钮
            if target == card_id:  # 当前卡被删时还要检查账号是否失去授权
                self.assertEqual(db.license_payload(uid), updated)  # 删除旧卡不能影响当前授权
        empty = signed(desktop.get("/api/v1/auth/status?license=1", headers=headers, **options))["license"]  # 再次查询桌面端，看是否已回到未授权状态
        self.assertEqual(empty["status"], "none")  # 删掉当前卡后账号回到未授权状态
        self.assertIsNone(empty["code_tail"])  # 清除账号上的卡密尾号
        self.assertEqual(empty["card_providers"], [])  # 不再保留这张卡开放的模型渠道
        self.assertFalse(db.redeem_card(new_card, uid)["ok"])  # 已删除的卡密不能再次兑换
        refreshed = signed(desktop.post("/api/v1/auth/refresh", headers=headers, **options))  # 验证刷新令牌仍然可以续期
        self.assertTrue(refreshed["access_token"])  # 检查是否签发了新的访问令牌
        db.delete_account(uid)  # 删除本用例创建的账号

    def test_card_delete_guards_and_atomicity(self):  # 检查删卡前的限制和多条数据库操作能否一起回滚
        uid = db.create_account("delete-card@example.invalid", "test")  # 给删卡测试单独建一个账号
        code = db.create_cards("month", 30, 1, "tester")[0]  # 生成一张还没使用的测试卡
        row = db.list_cards()[0]  # 取出管理列表中最新的记录
        card_id = row["id"]  # 后面用编号定位，不依赖列表顺序

        def remove(snapshot):  # 提交指定卡密的删除请求
            return db.delete_card(card_id, snapshot["code_tail"], snapshot["delete_revision"],  # 调用实际的事务方法删除指定卡密
                                  "tester", "127.0.0.1")[0]  # 模拟本机管理员操作，只取是否成功的标志

        self.assertFalse(remove(dict(row, code_tail="0000")))  # 确认尾号不对时拒绝删除
        self.assertTrue(db.redeem_card(code, uid)["ok"])  # 先把测试卡绑到这个账号
        self.assertFalse(remove(row))  # 兑换后旧的删除请求应该失效
        before = db.list_cards()[0]  # 保存操作前的记录，稍后模拟旧表单
        self.assertTrue(db.extend_card(card_id, 1, "used:30", "tester", "127.0.0.1")[0])  # 给已经使用的卡增加一天
        self.assertFalse(remove(before))  # 加时前打开的删除表单不能再用
        before = db.list_cards()[0]  # 记下换卡之前的授权关系
        replacement = db.create_cards("day", 1, 1, "tester")[0]  # 再创建一张用于替换旧授权的卡
        self.assertTrue(db.redeem_card(replacement, uid)["ok"])  # 换一张卡作为当前授权
        self.assertFalse(remove(before))  # 换卡后也要拒绝之前的删除请求
        self.assertTrue(db.set_card_ban(card_id, "test", "tester", "127.0.0.1"))  # 给旧卡加上封禁标记
        history = next(c for c in db.list_cards() if c["id"] == card_id)  # 从列表中找回已经被替换的历史卡
        self.assertTrue(remove(history))  # 用最新记录删除历史卡
        self.assertFalse(remove(history))  # 同一张卡只能删一次
        self.assertEqual(db.license_payload(uid)["code_tail"], replacement[-4:])  # 账号应该仍然绑定替换后的卡

        # 在临时库中模拟审计写入失败，卡密和授权必须同时回滚。
        current = db.list_cards()[0]  # 取出当前提供授权的卡密记录
        card_id = current["id"]  # 保存即将删除的卡密编号
        with db.cursor(commit=True) as cur:  # 在测试库里准备一次可控的写入失败
            cur.execute("CREATE TRIGGER fail_log BEFORE INSERT ON admin_logs FOR EACH ROW "  # 用临时触发器让审计日志写入报错
                        "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='test log failure'")  # 故意中断这次写入，检查删除能否一起回滚
        with self.assertRaisesRegex(db.mysql.connector.Error, 'test log failure'):  # 这里预期抛出异常，防止错误输入被当成成功处理
            remove(current)  # 尝试删除刚才选中的现用卡
        with db.cursor(commit=True) as cur:  # 回滚检查后恢复测试库的正常写入
            cur.execute("DROP TRIGGER fail_log")  # 移除专门用来模拟报错的触发器
        self.assertEqual(db.get_license(uid)["card_id"], card_id)  # 写日志失败时，授权关系要一起回滚
        self.assertEqual(db.list_cards()[0]["id"], card_id)  # 回滚后卡密列表里仍能查到这张卡
        with ThreadPoolExecutor(max_workers=2) as pool:  # 同时提交两份删除请求
            self.assertCountEqual(list(pool.map(remove, [current, current])), [True, False])  # 同时删除两次，只允许其中一次成功
        self.assertIsNone(db.get_license(uid))  # 删除当前卡后清掉对应授权
        self.assertIsNotNone(db.get_account(uid))  # 保留用户账号
        logs = [r for r in db.list_admin_logs() if r["action"] == "delete_card"]  # 筛出本轮删卡产生的审计记录
        self.assertEqual(len(logs), 2)  # 两次成功删除各留一条操作记录
        self.assertNotIn(code, str(logs))  # 日志中不能出现旧卡的完整卡密
        self.assertNotIn(replacement, str(logs))  # 新卡的完整卡密也不能写进日志
        for status in ("unused", "disabled"):  # 换不同的卡密状态继续检查删除规则
            code = db.create_cards("day", 1, 1, "tester")[0]  # 为每种状态单独创建测试卡
            card_id = db.list_cards()[0]["id"]  # 记下新卡的编号
            db.set_card_status(card_id, status)  # 把卡调整到当前用例需要的状态
            self.assertTrue(remove(db.list_cards()[0]))  # 没有兑换过的卡也可以删除
            self.assertFalse(db.redeem_card(code, uid)["ok"])  # 删除后拿原卡密也不能兑换

    def test_card_extension(self):  # 核对不同状态下的加时规则和并发提交结果
        uid = db.create_account("extend@example.invalid", "test")  # 创建独立账号，避免和删卡用例共用授权
        def issue():  # 准备一张供本轮测试使用的卡密
            code = db.create_cards("month", 30, 1, "tester")[0]  # 生成一张测试卡并保留兑换用的完整卡密
            return code, db.list_cards(code[-4:])[0]["id"]  # 同时返回管理页中对应的记录

        def extend(card, days, revision):  # 按页面上的状态标记申请加时
            return db.extend_card(card, days, revision, "tester", "127.0.0.1")[0]  # 模拟管理员使用当前看到的状态申请加时

        code, card = issue()  # 取出兑换码和后台记录
        db.set_card_status(card, "disabled")  # 先把卡调到限制使用的状态
        self.assertFalse(extend(card, 1, "unused:30"))  # 已停用的卡不能加时
        db.set_card_status(card, "unused")  # 再恢复卡密，准备并发提交
        with ThreadPoolExecutor(max_workers=2) as pool:  # 让两个线程拿相同的状态标记同时加时
            results = list(pool.map(lambda _: extend(card, 1, "unused:30"), range(2)))  # 单独复制一份results，方便后面修改
        self.assertCountEqual(results, [True, False])  # 同时提交相同的加时请求，只生效一次
        self.assertTrue(db.redeem_card(code, uid)["ok"])  # 加时后仍能正常兑换
        self.assertEqual(db.license_payload(uid)["days_left"], 31)  # 兑换时要算上刚加的那一天
        self.assertFalse(extend(card, 1, "unused:31"))  # 兑换后不能沿用未使用时的表单
        db.set_card_ban(card, "test", "tester", "127.0.0.1")  # 设定封禁原因，检查封禁卡不能加时
        self.assertFalse(extend(card, 1, "used:31"))  # 已封禁的卡也不能加时
        db.set_card_ban(card, None, "tester", "127.0.0.1")  # 解除测试封禁，继续检查过期授权
        with db.cursor(commit=True) as cur:  # 在测试库里模拟卡密已过期
            cur.execute("UPDATE licenses SET expires_at=NOW()-INTERVAL 15 DAY WHERE account_id=%s", (uid,))  # 把授权到期时间改到过去
        self.assertEqual(db.license_payload(uid)["status"], "expired")  # 先确认这份授权已经过期
        now = datetime.now().replace(microsecond=0)  # 固定当前时刻，便于核对重新计时的结果
        with patch.object(db, "_now", return_value=now):  # 固定当前时间，方便核对续费后的到期日
            self.assertTrue(extend(card, 365, "used:31"))  # 给过期的卡续上一年
            self.assertEqual(db.get_license(uid)["expires_at"], now + timedelta(days=365))  # 过期后续费从当前时间开始算
            self.assertEqual(db.license_payload(uid)["status"], "active")  # 续费后恢复授权
        self.assertTrue(extend(card, 1, "used:396"))  # 有效期内再加一天
        self.assertEqual(db.get_license(uid)["expires_at"], now + timedelta(days=366))  # 这一天应接在刚续的一年后面
        replacement, other = issue()  # 用另一张卡接替当前授权
        self.assertTrue(db.redeem_card(replacement, uid)["ok"])  # 换一张卡接管授权
        after = db.get_license(uid)  # 读取续卡后的授权，避免误改旧卡
        self.assertFalse(extend(card, 30, "used:397"))  # 旧卡不能再给账号续费
        self.assertEqual(db.get_license(uid), after)  # 旧卡的请求不能改动新授权
        with db.cursor(commit=True) as cur:  # 准备一条不能继续加时的授权记录
            cur.execute("UPDATE licenses SET status='revoked' WHERE account_id=%s", (uid,))  # 修改授权状态来模拟失效场景
        self.assertFalse(extend(other, 30, "used:30"))  # 被撤销的授权不能靠加时恢复
        logs = [r for r in db.list_admin_logs() if r["target"] == str(card) and r["action"] == "extend_card"]  # 只统计真正写入的加时日志
        self.assertEqual(len(logs), 3)  # 只有成功的三次加时才记入日志
        db.delete_account(uid)  # 删除本次用例创建的账号
        self.assertFalse(extend(other, 30, "used:30"))  # 账号删除后不能再给原卡加时

    def test_history(self):  # 检查历史版本同步是否会重复或倒退
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))  # 创建用完自动清理的发行目录
        self.enterContext(patch.object(db.config, "ROOT_DIR", root))  # 把服务端项目路径临时指向这里
        for folder, filename, version in (("dist", "release", "0.3.22"),  # 准备当前发行清单
                                          ("releases", "0.3.21", "0.3.21")):  # 再准备一个旧版的历史清单
            path = root / "installer" / folder  # 拼出清单所在的目录
            path.mkdir(parents=True)  # 补齐必要的父目录
            (path / (filename + ".json")).write_text(json.dumps(  # 把测试清单写成 JSON 文件
                dict(version=version, sha256="a" * 64)), encoding="utf8")  # 给出版本号和示例摘要
        (root / "installer/dist/YvxinAgent-Setup.exe").write_bytes(b"test")  # 放一个同名文件模拟安装包
        db.upsert_version("0.3.9", "0.3.9", releases.SETUP_PATH, "", "notes")  # 数据库中预先保留一个更旧的版本
        releases.sync_build_history()  # 第一次导入构建历史
        releases.sync_build_history()  # 再导入一次检查会不会重复
        self.assertEqual(len(db.list_versions()), 3)  # 两个清单加一条旧记录，总共三条
        self.assertEqual(db.get_active_version()["version"], "0.3.22")  # 最新的构建版本应该生效
        db.upsert_version("0.4.0", "0.4.0", "https://example.org/setup.exe", "b"*64, "notes")  # 手动发布一个比本地构建更新的版本
        releases.sync_build_history()  # 重新扫描现有的旧构建
        self.assertEqual(db.get_active_version()["version"], "0.4.0")  # 历史同步不能覆盖更新的手动发布版本


if __name__ == "__main__":  # 仅在直接运行脚本时执行
    unittest.main()  # 发现并运行本文件的测试
