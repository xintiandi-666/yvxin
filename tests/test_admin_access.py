"""后台仅本机直连，普通登录和版本检查允许局域网访问。"""  # 分别验证本机后台和局域网用户入口
import sys  # 访问 Python 的运行参数和模块路径
import unittest  # 使用标准库的测试用例和断言
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import patch  # 临时替换被测代码的依赖

from flask import Flask  # 创建测试用的 Flask 应用

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server-api"))  # 从测试目录回到项目根目录，加载服务端模块
from routes import admin, api, landing, web_auth  # 加载后台、客户端、官网和账号路由


class AdminAccessTests(unittest.TestCase):  # 检查后台访问范围和管理员会话
    def setUp(self):  # 每个用例开始前重新准备环境
        # 单元测试只模拟持久层，真实重启恢复由临时 MySQL 库验证。
        self.sessions = {}  # 在内存中记录会话属于哪个管理员

        def create(key, uid, ttl, revoke_all):  # 模拟数据库新建管理员会话
            if revoke_all:  # 如果要求旧会话全部失效
                for token, owner in list(self.sessions.items()):  # 复制一份列表，方便边查边删
                    if owner == uid:  # 只处理同一管理员的会话
                        self.sessions.pop(token)  # 撤销这份旧会话
            self.sessions[key] = uid  # 保存新的会话归属

        self.enterContext(patch.multiple(admin.db, create_admin_session=create,  # 用内存操作代替数据库写入
            touch_admin_session=lambda key, uid, ttl: self.sessions.get(key) == uid,  # 续期时检查会话是否属于本人
            revoke_admin_session=lambda key: self.sessions.pop(key, None)))  # 退出时移除对应记录
        app = Flask(__name__)  # 创建独立的测试应用
        app.secret_key = "test"  # 用固定的测试密钥签名会话
        app.testing = True  # 把服务端异常直接交给测试处理
        for mod in (admin, api, landing, web_auth):  # 遍历后台、客户端、官网和账号模块
            app.register_blueprint(mod.bp)  # 注册各模块的实际路由
        self.client = app.test_client()  # 在进程内模拟浏览器发请求
        self.lan = dict(base_url="http://192.168.50.10:47821",  # 模拟局域网服务端
                        environ_base={"REMOTE_ADDR": "192.168.50.11"})  # 请求来自同一网段的另一台电脑

    def test_model_log_navigation(self):  # 检查模型日志和操作日志是否分开展示
        with self.client.session_transaction() as cookie:  # 直接访问测试浏览器的会话
            admin._begin_admin(cookie, 1, "tester")  # 先登录后台
        # 准备测试用的模型调用记录
        # 准备管理页要显示的操作日志
        with patch.object(admin.db, "list_model_logs", return_value=[]) as models, \
                patch.object(admin.db, "list_admin_logs", return_value=[]) as operations, \
                patch.object(admin.db, "recent_events", return_value=[]) as events:  # 也记录账号事件查询
            page = self.client.get("/admin/logs").text  # 打开后台操作日志页
            self.assertIn('href="/admin/model-logs"', page)  # 页面应有模型日志入口
            self.assertIn("后台操作日志", page)  # 操作日志标题应可见
            self.assertIn("账号事件", page)  # 同时列出账号事件
            self.assertNotIn("输入 / 输出 Token", page)  # 此页不应显示模型用量列
            models.assert_not_called()  # 也不应查询模型日志
            page = self.client.get("/admin/model-logs").text  # 通过独立入口查看模型日志
            self.assertIn("输入 / 输出 Token", page)  # 这里才显示输入和输出用量
            self.assertNotIn("后台操作日志", page)  # 模型页不应混入后台操作
            self.assertNotIn("账号事件", page)  # 也不应混入账号事件
            models.assert_called_once_with(200)  # 只取一次最近 200 条模型记录
            operations.assert_called_once_with(200)  # 操作日志同样只查询一次
            events.assert_called_once_with(200)  # 核对账号事件查询次数和上限

    def test_card_extension_requires_admin_token_and_preset(self):  # 验证加时接口要求管理员身份、表单令牌和规定天数
        path = '/admin/cards/12/extend'  # 以编号十二的测试卡为加时对象
        with patch.object(admin.db, 'extend_card', return_value=(True, '加时成功')) as extend:  # 检查后台实际收到的加时请求
            self.assertEqual(self.client.post(path).status_code, 404)  # 未登录时隐藏加时入口
            with self.client.session_transaction() as state:  # 在临时浏览器会话里建立管理员身份
                admin._begin_admin(state, 1, 'tester')  # 模拟管理员刚完成登录
                token = state['csrf_token']  # 取出本次会话能使用的表单令牌
            self.assertEqual(self.client.post(path).status_code, 403)  # 没有防伪令牌时拒绝加时
            form = dict(csrf_token=token, revision='used:30', days='30')  # 准备一份带防伪令牌的加时表单
            self.assertEqual(self.client.post(path, data=form, **self.lan).status_code, 404)  # 局域网请求也不能访问本机管理入口
            for days in ('', '-1', '0', '2', '31', '366', '30.0'):  # 空值、负数和不支持的天数都不应提交成功
                self.assertEqual(self.client.post(path, data=dict(form, days=days)).status_code, 400)  # 只接受页面预设的加时天数
            self.assertEqual(self.client.post(path, data=dict(form, revision='')).status_code, 400)  # 缺少卡片版本时拒绝加时
            extend.assert_not_called()  # 上面的无效请求都不能写入数据库
            for days in (1, 30, 365):  # 依次检查允许提交的三种时长
                self.assertEqual(self.client.post(path, data=dict(form, days=days)).status_code, 302)  # 表单有效时跳转回管理页
                extend.assert_called_with(12, days, 'used:30', 'tester', '127.0.0.1')  # 核对加时的卡号、天数和管理员信息

    def test_card_delete_requires_local_admin_csrf_and_confirmation(self):  # 验证删卡需要从本机登录后台、带令牌并确认尾号
        url = '/admin/cards/12/delete'  # 为删除操作准备单独的测试地址
        with patch.object(admin.db, 'delete_card', return_value=(True, '已删除')) as delete:  # 记录请求删除的是哪张卡
            self.assertEqual(self.client.post(url).status_code, 404)  # 未登录时隐藏删除入口
            with self.client.session_transaction() as state:  # 只在本次测试会话里保存管理员状态
                admin._begin_admin(state, 1, 'tester')  # 建立测试用的后台登录记录
                token = state['csrf_token']  # 删除请求必须带上同一会话的令牌
            form = dict(csrf_token=token, confirm_tail='a7k9', revision='unused:30:0:0:0', q='A7K9')  # 用小写尾号确认删除，保留原搜索条件
            self.assertEqual(self.client.get(url).status_code, 405)  # 直接打开链接不能删除卡密
            self.assertEqual(self.client.post(url, data=form, **self.lan).status_code, 404)  # 从局域网提交也不能删除
            self.assertEqual(self.client.post(url, data=dict(form, csrf_token='')).status_code, 403)  # 防伪令牌不对时拒绝请求
            for tail in ('', 'A7K', 'A7K99', '----'):  # 检查空尾号、长度错误和非法字符
                self.assertEqual(self.client.post(url, data=dict(form, confirm_tail=tail)).status_code, 400)  # 手动输入的尾号必须和要删的卡一致
            self.assertEqual(self.client.post(url, data=dict(form, revision='')).status_code, 400)  # 缺少记录版本时拒绝删除
            delete.assert_not_called()  # 校验没通过时不能删除任何卡
            self.assertEqual(self.client.post(url, data=form).location, '/admin/cards?q=A7K9')  # 成功后回到原来的尾号搜索结果
            delete.assert_called_once_with(12, 'A7K9', form['revision'], 'tester', '127.0.0.1')  # 核对实际删除的卡号、尾号和版本

    def test_admin_login_rotation(self):  # 检查登录后换令牌、撤销旧会话的行为
        self.client.get("/admin/login")  # 先访问登录页建立匿名会话
        with self.client.session_transaction() as state:  # 检查或设置测试浏览器的会话
            token = state["csrf_token"]  # 保存登录前的防伪令牌
        mock_admin = dict(id=42, username="tester", password_hash="test")  # 准备一个已有管理员
        # 用测试管理员资料检查登录流程
        # 指定这次管理员密码检查的结果
        # 记录测试产生的管理员操作
        with patch.object(admin.db, "get_admin", return_value=mock_admin), \
                patch.object(admin.security, "verify_password", return_value=True), \
                patch.object(admin.db, "add_admin_log"), \
                patch.object(admin.db, "list_model_logs", return_value=[]):  # 提供一个不含记录的日志页
            result = self.client.post("/admin/login", data=dict(username="tester",  # 以测试管理员身份提交表单
                                      password="test", csrf_token=token), headers={"Origin":"http://localhost"})  # 使用登录前取得的令牌和本机来源
            self.assertEqual(result.status_code, 302)  # 成功后应跳转
            self.assertEqual(self.client.get("/admin/model-logs").status_code, 200)  # 此时已能访问受保护的日志页
            with self.client.session_transaction() as state:  # 检查或设置测试浏览器的会话
                self.assertNotEqual(token, state["csrf_token"])  # 防伪令牌应随登录而更换
            admin._begin_admin({}, 42, "tester", revoke_all=True)  # 模拟同一管理员在别处登录并撤销旧会话
            self.assertEqual(self.client.get("/admin/model-logs").status_code, 404)  # 原浏览器应看不到日志页

    def test_local_browser_login_with_hidden_origin(self):  # 检查浏览器隐藏请求来源时能否安全登录
        base = "http://127.0.0.1:47821"  # 用本机回环地址模拟访问
        self.client.get("/admin/login", base_url=base)  # 先打开登录页获取 Cookie
        with self.client.session_transaction(base_url=base) as state:  # 读取回环地址下的会话
            form = dict(csrf_token=state["csrf_token"], username="tester", password="test")  # 组装一份有效的登录表单
        def submit(origin, site, data):  # 方便切换请求来源和站点标记
            return self.client.post("/admin/login", base_url=base, data=data,  # 向同一登录地址提交指定表单
                                    headers={"Origin": origin, "Sec-Fetch-Site": site})  # 模拟浏览器实际发送的两个来源头
        with patch.object(admin.db, "get_admin", return_value=dict(  # 模拟查询管理员记录
                # 用虚构的管理员资料模拟认证结果
                # 指定这次管理员密码检查的结果
                id=11, username="tester", password_hash="mock")) as lookup, \
                patch.object(admin.security, "verify_password", return_value=True), \
                patch.object(admin.db, "add_admin_log"):  # 阻止真实的管理日志写入
            for origin, site in [("null", "cross-site"), ("null", "none"),  # 覆盖跨站和缺少站点信息的来源
                                 ("http://127.0.0.1:1234", "same-site"),  # 同主机不同端口也要检查
                                 ("https://example.invalid", "same-origin")]:  # 还要防止外站冒充同源请求
                self.assertEqual(submit(origin, site, form).status_code, 403)  # 这些组合都应被拦截
            self.assertEqual(submit("null", "same-origin", {}).status_code, 403)  # 即使声称同源也不能缺少表单令牌
            lookup.assert_not_called()  # 无效请求应在查询账号前被拒绝
            self.assertEqual(submit("null", "same-origin", form).status_code, 302)  # 隐藏来源但同源且表单完整时允许登录

    def test_admin_revocation(self):  # 检查退出后台后旧会话能否再用
        with self.client.session_transaction() as state:  # 检查或设置测试浏览器的会话
            state["account_id"] = 99  # 同时保留一个普通用户的登录状态
            admin._begin_admin(state, 1, "tester")  # 把会话设为测试管理员已登录
            original = dict(state)  # 备份退出前的整份会话
        form = {"csrf_token": original["csrf_token"]}  # 准备退出表单
        with patch.object(admin.db, "add_admin_log"):  # 避免往数据库写入日志
            self.assertEqual(self.client.post("/admin/logout", data=form,  # 先试一次跨站退出
                             headers={"Origin": "https://example.invalid"}).status_code, 403)  # 即使令牌正确，外站请求也应被拒绝
            self.assertEqual(self.client.post("/admin/logout", data=form).status_code, 302)  # 正常退出后应跳转
        with self.client.session_transaction() as state:  # 检查或设置测试浏览器的会话
            self.assertEqual(state["account_id"], 99)  # 退出后台不影响普通用户
            state.update(original)  # 模拟浏览器重放原有会话
        self.assertEqual(self.client.get("/admin/model-logs").status_code, 404)  # 后台仍应拒绝访问

    def test_admin_expiration(self):  # 检查失效会话的处理
        with self.client.session_transaction() as state:  # 检查或设置测试浏览器的会话
            admin._begin_admin(state, 1, "tester")  # 把会话设为测试管理员已登录
            self.assertTrue(state.permanent)  # 确认管理员 Cookie 是持久的
        self.sessions.clear()  # 模拟服务端会话已经到期
        self.assertEqual(self.client.get("/admin/").location, "/admin/login")  # 访问后台首页应转去登录
        self.assertEqual(self.client.get("/admin/model-logs").status_code, 404)  # 受保护页面则继续隐藏

    def test_account_limits(self):  # 检查兑换限流是否按账号分开统计
        from extensions import allow_account_request  # 直接使用服务端的限流函数
        for i in range(5):  # 同一账号先请求五次
            self.assertTrue(allow_account_request("redeem", 987654321))  # 前五次都应放行
        self.assertFalse(allow_account_request("redeem", 987654321))  # 第六次应被限制
        self.assertTrue(allow_account_request("redeem", 987654322))  # 换个账号仍可请求

    def test_hidden_admin_routes(self):  # 检查未登录时是否隐藏后台地址
        for path in ("/admin/accounts", "/admin/cards", "/admin/unknown"):  # 对照真实管理页和不存在的页面
            response = self.client.get(path)  # 以未登录身份访问
            self.assertEqual(response.status_code, 404)  # 三者都应返回找不到页面
            self.assertNotIn("Location", response.headers)  # 不能用跳转地址暴露后台入口
        with self.client.get("/admin/admin-static/admin.css") as css:  # 单独请求登录页需要的样式
            self.assertEqual(css.status_code, 200)  # 样式文件应能正常加载

    def test_local_dashboard_login_redirect(self):  # 检查本机访问后台首页的跳转
        for path in ("/admin", "/admin/"):  # 覆盖带斜杠和不带斜杠的写法
            response = self.client.get(path, base_url="http://127.0.0.1:47821", follow_redirects=True)  # 从回环地址访问并跟随跳转
            self.assertEqual(response.status_code, 200)  # 确认请求成功
            self.assertEqual(response.request.path, "/admin/login")  # 最终应到后台登录地址
            self.assertIn("管理员登录", response.text)  # 检查页面确实是管理员登录页
            self.assertEqual(self.client.get(path, **self.lan).status_code, 404)  # 内网远端不能走这条跳转
            self.assertEqual(self.client.post(path).status_code, 404)  # 直接提交表单也不开放

    def test_local_access(self):  # 检查本机常用的三种地址
        for host in ("localhost", "127.0.0.1", "[::1]"):  # 覆盖本机域名和两种回环地址
            response = self.client.get("/admin/login", base_url=f"http://{host}:47821")  # 逐个尝试打开管理登录页
            self.assertEqual(response.status_code, 200)  # 确认请求成功

    def test_admin_blocked_even_with_session(self):  # 检查远程访问不能借用已有后台会话
        with self.client.session_transaction() as cookie:  # 直接访问测试浏览器的会话
            admin._begin_admin(cookie, 1, "tester")  # 给浏览器一份真实格式的管理员会话
        for path in ("/admin", "/admin/", "/admin/login", "/admin/admin-static/admin.css",  # 覆盖后台入口、登录页和样式文件
                     "/admin/accounts", "/admin/versions", "/admin/model-logs"):  # 还要检查各个业务页面
            with self.subTest(path=path):  # 出错时指出具体路径
                result = self.client.get(path, environ_base=self.lan["environ_base"])  # 保留会话但改成远端来源
                self.assertEqual(result.status_code, 404)  # 所有这些地址都应隐藏
        self.assertEqual(self.client.post("/admin/logout", **self.lan).status_code, 404)  # 退出接口也不能远程调用
        self.assertEqual(self.client.get("/admin/login", base_url=self.lan["base_url"]).status_code, 404)  # 使用内网主机名也应被拦截
        self.assertEqual(self.client.get("/admin/login", headers={"X-Forwarded-For":"192.168.50.11"}).status_code, 404)  # 带有远端转发地址的请求不能进入后台

    def test_user_access(self):  # 确认普通客户端仍可以通过局域网使用服务
        with patch.object(api, "current_release", return_value={  # 提供一个固定的当前版本
                "version": "1.0", "download_url": "/download/YvxinAgent-Setup.exe"}):  # 给出对应的安装包路径
            self.assertEqual(self.client.get("/api/v1/version", **self.lan).status_code, 200)  # 内网客户端应能查询版本
        with patch.object(web_auth.db, "desktop_waiting", return_value=True):  # 模拟客户端已在等待登录
            response = self.client.get("/login?mode=code&device_id=d&challenge=c", **self.lan)  # 从同一局域网访问验证码登录页
            self.assertEqual(response.status_code, 200)  # 确认请求成功

    def test_signed_out_account_goes_home(self):  # 检查未登录时访问账号页的去向
        self.assertEqual(self.client.get("/account").location, "/")  # 未登录用户应回到官网首页

    def test_no_standalone_login(self):  # 检查缺少客户端配合时网页登录是否关闭
        for path in ("/login", "/login?mode=code", "/login/success", "/register"):  # 覆盖登录、成功和注册页面
            response = self.client.get(path)  # 不带设备信息直接访问
            self.assertEqual(response.status_code, 404)  # 这些入口都应隐藏
        for path in ("/login", "/login/send-code", "/register/verify"):  # 再试直接提交几种账号表单
            self.assertEqual(self.client.post(path).status_code, 404)  # 后台同样不应接受孤立的表单请求

    def test_browser_can_arrive_first(self):  # 检查网页先于客户端轮询到达的情况
        with patch.object(web_auth.db, "desktop_waiting", side_effect=[None, True, False]):  # 模拟暂未确认、正在等待和等待结束
            path = "/login?mode=code&device_id=d&challenge=c"  # 准备带有设备信息的登录链接
            self.assertEqual(self.client.get(path).status_code, 200)  # 短暂等待后匹配到客户端应正常打开
            self.assertEqual(self.client.get(path).status_code, 404)  # 等待结束后再次访问应被拒绝
