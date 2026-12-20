"""用已签发的令牌和浏览器 Cookie 验证封禁，无需操作真实账号。"""  # 用现有登录凭据检查封禁是否立即生效
import sqlite3  # 用内存数据库保存测试记录
import sys  # 访问 Python 的运行参数和模块路径
import unittest  # 使用标准库的测试用例和断言
from contextlib import contextmanager  # 让生成器负责准备和清理测试资源
from datetime import datetime  # 构造测试用的时间点
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import patch  # 临时替换被测代码的依赖

from flask import Flask  # 创建测试用的 Flask 应用

ROOT = Path(__file__).resolve().parents[1]  # 取测试目录的上一级作为项目根目录
sys.path[:0] = [str(ROOT / 'client'), str(ROOT / 'server-api')]  # 同时加载客户端和服务端模块
from routes import api, web_auth  # 加载客户端接口和网页登录路由
import db  # 调用服务端的数据库操作


class BanFlowTests(unittest.TestCase):  # 覆盖桌面端和浏览器的封禁场景
    def setUp(self):  # 每个用例开始前重新准备环境
        # 仅适配参数绑定和时间类型，封禁、票据和会话查询使用实际业务 SQL。
        self.conn = sqlite3.connect(':memory:')  # 在内存里建一个一次性数据库
        self.addCleanup(self.conn.close)  # 测试结束就关闭连接
        self.conn.row_factory = sqlite3.Row  # 允许按列名取值
        # 准备封禁流程要用的表和初始数据
        # 账号表记录状态、封禁期限和原因
        # 放入两个正常账号用于对照
        # 补上查询验证码需要的邮箱字段
        # 记录验证码用途和使用状态
        # 补上网页登录时间
        # 补上登录来源地址
        # 会话表区分设备、令牌类型和失效时间
        # 保留封禁历史和操作者
        # 票据表记录是否已经兑换
        # 两个账号各留一张未用的票据
        self.conn.executescript("""
            CREATE TABLE accounts (id INTEGER, status TEXT, ban_until TEXT, ban_reason TEXT, ban_note TEXT);
            INSERT INTO accounts VALUES (1,'active',NULL,NULL,NULL),(2,'active',NULL,NULL,NULL);
            ALTER TABLE accounts ADD COLUMN email TEXT;
            CREATE TABLE email_codes (email TEXT, purpose TEXT, used INTEGER);
            ALTER TABLE accounts ADD COLUMN last_login_at TEXT;
            ALTER TABLE accounts ADD COLUMN last_login_ip TEXT;
            CREATE TABLE sessions (jti TEXT, account_id INTEGER, device_id TEXT, token_type TEXT, expires_at TEXT, revoked INTEGER DEFAULT 0);
            CREATE TABLE ban_records (account_id, violation_no, ban_type, reason, note, start_at, end_at, operator);
            CREATE TABLE login_tickets (ticket, account_id, used_at);
            INSERT INTO login_tickets VALUES ('pending',1,NULL),('other',2,NULL);
        """)  # 表和初始数据准备完毕
        conn = self.conn  # 让下面的适配器复用同一个内存库

        class Adapter:  # 让 SQLite 提供业务代码用到的游标接口
            def execute(self, sql, args):  # 把服务端的查询交给内存库执行
                values = [v.isoformat(' ') if isinstance(v, datetime) else v for v in args]  # 时间参数先转成 SQLite 可存的文本
                self.result = conn.execute(sql.replace('%s', '?').replace('NOW()', 'CURRENT_TIMESTAMP'), values)  # 换成 SQLite 能识别的占位符和时间函数

            def fetchone(self):  # 读取一行并还原业务代码需要的数据类型
                row = self.result.fetchone()  # 先从上次查询中取一行
                if row is None:  # 没查到记录时
                    return None  # 沿用查无结果的返回值
                data = dict(row)  # 把行对象转为可修改的字典
                for k in ('expires_at', 'ban_until'):  # 只处理这两个时间字段
                    if data.get(k):  # 跳过缺失或空的时间值
                        data[k] = datetime.fromisoformat(data[k])  # 把时间字符串还原成日期时间对象
                return data  # 返回处理好的记录

        @contextmanager  # 允许业务代码用 with 打开游标
        def cursor(commit=False):  # 参数和原数据库函数保持一致
            with conn:  # 操作成功时提交，异常时回滚
                yield Adapter()  # 把适配后的游标交给查询逻辑

        self.enterContext(patch.object(db, 'cursor', cursor))  # 测试期间所有业务查询都走内存库
        self.app = Flask(__name__)  # 为本用例建立独立应用
        self.app.secret_key = 'local-test'  # 用本地测试密钥签名会话
        self.app.register_blueprint(api.bp)  # 加载桌面端接口
        self.app.register_blueprint(web_auth.bp)  # 加载网页账号功能
        self.client = self.app.test_client()  # 创建应用内的请求客户端
        self.access = api._issue(1, 'desktop', 'access', 3600)  # 给账号一签发一小时的访问令牌
        self.refresh = api._issue(1, 'desktop', 'refresh', 3600)  # 同时签发该账号的刷新令牌
        self.other = api._issue(2, 'desktop', 'refresh', 3600)  # 给账号二签发不受封禁影响的令牌

    def call(self, path, token, method='get'):  # 统一发送带设备和登录凭据的接口请求
        return getattr(self.client, method)('/api/v1/' + path, headers={  # 按指定的请求方式访问客户端接口
            'Authorization': 'Bearer ' + token, 'X-Device-Id': 'desktop'})  # 请求头携带令牌和原设备标识

    def test_existing_sessions_and_pending_ticket(self):  # 检查已有会话和待兑换票据会不会一起失效
        self.assertEqual(self.call('auth/status', self.refresh).status_code, 200)  # 先确认封禁前令牌有效
        db.ban_account(1, 2, 'test')  # 封禁第一个账号
        for path, token, method in [('me', self.access, 'get'), ('auth/status', self.refresh, 'get'),  # 检查账号资料和会话状态查询
                                    ('auth/refresh', self.refresh, 'post'), ('chat', self.access, 'post')]:  # 再检查刷新和聊天请求
            self.assertEqual(self.call(path, token, method).status_code, 403)  # 封禁期间这些请求都应返回禁止访问
        self.assertEqual(self.call('auth/status', self.other).status_code, 200)  # 第二个账号仍能查询状态
        used = dict(self.conn.execute('SELECT ticket,used_at FROM login_tickets'))  # 按票据名称收集各自的使用时间
        self.assertIsNotNone(used['pending'])  # 被封账号的未用票据应已作废
        self.assertIsNone(used['other'])  # 另一张票据应原样保留
        db.unban_account(1)  # 解除账号一的封禁
        self.assertEqual(self.call('auth/status', self.refresh).status_code, 401)  # 解封也不能复用旧刷新令牌
        self.assertEqual(self.call('me', self.access).status_code, 401)  # 旧访问令牌同样不能恢复

    def test_desktop_detects_signed_ban_without_another_login(self):  # 检查桌面端能否在下次登录前发现封禁
        from app.api import ServerAPI  # 用客户端发起服务端请求
        import requests  # 向测试服务发送 HTTP 请求
        api_client = ServerAPI("http://localhost", self.access, self.refresh, "desktop")  # 用现有令牌创建真实的客户端对象

        def get(url, headers, timeout, params=None):  # 把客户端请求转给本地测试应用
            response = self.client.get("/api/v1/auth/status", headers=headers, query_string=params)  # 让实际路由处理请求头和查询参数
            result = requests.Response()  # 把 Flask 响应包装成客户端认识的格式
            result.status_code = response.status_code  # 沿用服务端状态码
            result._content = response.data  # 保留响应内容和签名
            return result  # 交给真实客户端继续解析

        with patch("requests.get", side_effect=get):  # 拦截网络读取，改用本地应用
            self.assertIsNone(api_client.check_session(self.refresh))  # 会话正常时不应有错误提示
            lic = {"status": "active", "card_providers": ["glm"]}  # 准备一个可用的模型授权
            with patch.object(db, "license_payload", return_value=lic):  # 让数据库返回测试授权
                self.assertEqual(api_client.check_session(self.refresh, include_license=True), lic)  # 要求包含授权时应收到完整内容
            db.ban_account(1, 2, "test")  # 在会话期间封禁账号
            self.assertIn("封禁", api_client.check_session(self.refresh))  # 再次检查就应看到封禁提示
        with patch("requests.get", side_effect=requests.ConnectionError("offline")):  # 模拟客户端暂时断网
            self.assertIsNone(api_client.check_session(self.refresh))  # 网络故障不能被误判为封禁

    def test_web_cookie_cannot_redeem_after_ban(self):  # 确认网页不能凭旧 Cookie 在封禁后兑换
        with self.app.test_request_context():  # 模拟一次真实的网页请求
            web_auth._start_web_session(1)  # 建立账号一的网页登录会话
            from flask import session  # 取得当前请求的会话对象
            saved = dict(session)  # 备份封禁前的登录信息
            self.assertIsNotNone(db.get_account(1)["last_login_at"])  # 确认登录时间已写入数据库
        with self.client.session_transaction() as cookie:  # 直接访问测试浏览器的会话
            cookie.update(saved, admin_name='admin')  # 让用户和管理员登录信息共存
        db.ban_account(1, 2, 'test')  # 封禁普通用户
        with patch.object(db, 'redeem_card') as redeem:  # 监视真正的卡密兑换函数
            self.assertEqual(self.client.post('/account/redeem').status_code, 403)  # 旧 Cookie 发起的兑换应被拦截
            redeem.assert_not_called()  # 请求不应该执行到兑换逻辑
        with self.client.session_transaction() as cookie:  # 直接访问测试浏览器的会话
            self.assertNotIn('account_id', cookie)  # 被封的用户身份应被清除
            self.assertEqual(cookie['admin_name'], 'admin')  # 管理员会话仍须保留
        db.unban_account(1)  # 解除账号封禁
        with self.client.session_transaction() as cookie:  # 直接访问测试浏览器的会话
            cookie.update(saved)  # 模拟客户端再次送来旧会话
        self.assertEqual(self.client.get('/account').status_code, 302)  # 仍应跳转，不能直接打开账号页


if __name__ == '__main__':  # 仅在直接运行脚本时执行
    unittest.main()  # 发现并运行本文件的测试
