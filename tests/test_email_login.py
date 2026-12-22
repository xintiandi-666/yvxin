"""隔离数据库和 SMTP，验证邮箱验证流程及绑定时的凭据处理。"""  # 不连接真实邮箱，检查发码和绑定

import json  # 读写 JSON 数据
from email import policy  # 按标准邮件格式解码
from email.parser import BytesParser  # 把原始邮件字节解析成消息
import sys  # 访问 Python 的运行参数和模块路径
import tempfile  # 把测试文件放在临时目录
import unittest  # 使用标准库的测试用例和断言
from datetime import datetime, timedelta  # 以当前时间为基准计算期限
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import patch  # 临时替换被测代码的依赖

from flask import Flask  # 创建测试用的 Flask 应用

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server-api"))  # 从测试目录回到项目根目录，加载服务端模块
from routes import web_auth  # 加载网页账号路由
import config  # 读取服务端配置
import mailer  # 调用邮件发送模块


class EmailLoginTests(unittest.TestCase):  # 模拟网页登录时的邮箱验证
    def setUp(self):  # 每个用例开始前重新准备环境
        app = Flask(__name__)  # 创建独立的测试应用
        app.secret_key = "test"  # 用固定的测试密钥签名会话
        app.register_blueprint(web_auth.bp)  # 接入网页账号路由
        self.client = app.test_client()  # 在进程内模拟浏览器发请求
        with self.client.session_transaction() as session:  # 准备一个已有表单令牌的浏览器
            session["csrf_token"] = "test"  # 固定防伪令牌，便于重复提交
        self.form = dict(email="test@example.org", csrf_token="test",  # 填写测试邮箱和匹配的令牌
                         device_id="desktop", challenge="challenge")  # 带上客户端等待登录时使用的设备参数
        self.db = self.enterContext(patch.object(web_auth, "db"))  # 拦截网页认证模块的数据库操作
        self.db.get_account_by_email.return_value = {"id": 1, "password_hash": "hash", "status": "active"}  # 默认模拟一个状态正常的已注册账号
        self.db.expire_ban_if_needed.side_effect = lambda account: account  # 不改变本次测试设置的账号状态
        self.db.login_failures.return_value = 0  # 初始时没有登录失败记录
        self.db.bump_email_code_attempts.return_value = 1  # 模拟验证码已经试过一次
        self.db.issue_email_code.return_value = (7, "012345")  # 固定验证码编号，保留开头的零
        self.db.get_email_code.return_value = dict(  # 模拟查到刚生成的验证码
            id=7, attempts=0, expires_at=datetime.now() + timedelta(minutes=1), code="012345")  # 让它在一分钟内可用且尚未尝试
        self.enterContext(patch.object(mailer, "configured", return_value=True))  # 默认认为发件服务已配置
        self.send = self.enterContext(patch.object(mailer, "send_code", return_value=(True, "ok")))  # 只记录发送请求，不发真实邮件
        self.finish = self.enterContext(patch.object(web_auth, "_finish_login", return_value="ok"))  # 监视验证通过后是否完成登录

    def test_delete_confirmation_in_both_languages_still_requires_email_code(self):  # 中文或英文确认文字都不能代替邮箱验证码
        self.db.get_account.return_value = dict(id=1, email=self.form["email"], status="active")  # 模拟当前邮箱对应的正常账号
        self.db.session_valid.return_value = True  # 让测试会话通过登录检查
        for phrase in ("注销", "DELETE"):  # 中文和英文确认语都单独验证
            with self.subTest(phrase=phrase):  # 失败时在报告里标出具体语言
                with self.client.session_transaction() as session:  # 准备当前测试用户的网页会话
                    session["account_id"] = 1  # 只允许操作当前登录的账号
                    session["web_session_id"] = "test-session"  # 补上服务端检查登录状态需要的会话编号
                self.db.reset_mock()  # 每轮单独统计数据库调用，避免沿用上次结果
                form = dict(confirm_text=phrase, csrf_token="test", code="012345")  # 把本轮确认词和验证码一起交给注销表单
                for change, status in [({"csrf_token": ""}, 403), ({"confirm_text": "delete"}, 400),  # 逐项修改确认信息并核对返回状态
                                       ({"code": "999999"}, 401)]:  # 即使手动确认语正确，验证码错误也要被拒绝
                    response = self.client.post("/account/delete", data={**form, **change})  # 提交一份测试表单，记下返回结果
                    self.assertEqual(response.status_code, status)  # 逐个核对无效注销请求的返回状态
                    self.db.delete_account.assert_not_called()  # 确认不完整时不能删除账号
                self.db.consume_email_code.assert_not_called()  # 也不能提前用掉验证码
                response = self.client.post("/account/delete", data=form)  # 提交一份测试表单，记下返回结果
                self.assertEqual(response.status_code, 302)  # 注销成功后页面应跳转
                self.db.get_email_code.assert_called_with(self.form["email"], "delete")  # 核对查找的是当前账号的注销验证码
                self.db.consume_email_code.assert_called_once_with(7)  # 验证码只消费一次
                self.db.delete_account.assert_called_once_with(1)  # 账号也只删除一次

    def test_password_needs_code_before_authorization(self):  # 确认只输入正确密码还不够
        with patch.object(web_auth.security, "verify_password", return_value=True):  # 模拟密码已通过校验
            response = self.client.post("/login", data=dict(self.form, password="password"))  # 从网页登录页提交账号密码
        self.assertIn("验证码登录", response.text)  # 页面接下来应要求验证码
        self.assertIn('value="challenge"', response.text)  # 当前登录的随机串应保留在表单里
        self.send.assert_called_once_with(self.form["email"], "012345", "login")  # 核对收件人、验证码和用途
        self.finish.assert_not_called()  # 此时还不能授权
        self.assertEqual(self.client.post("/login", data=dict(self.form, mode="code", code="999999")).status_code, 401)  # 输入错误验证码应被拒绝
        self.finish.assert_not_called()  # 验证失败后仍不能登录
        self.db.consume_email_code.side_effect = [True, False]  # 模拟同一验证码只能消费一次
        form = dict(self.form, mode="code", code="012345")  # 准备正确的登录验证码
        self.assertEqual(self.client.post("/login", data=form).text, "ok")  # 第一次使用应该成功
        self.assertEqual(self.client.post("/login", data=form).status_code, 401)  # 第二次提交同一码应失败
        self.finish.assert_called_once()  # 整段流程只应完成一次登录

    def test_block_before_issuing_login_code(self):  # 确认受限账号在生成验证码前就被拦截
        for status in ("banned", "disabled"):  # 分别覆盖封禁和停用
            self.db.get_account_by_email.return_value["status"] = status  # 切换数据库返回的账号状态
            self.db.ban_payload.return_value = {"message": "封禁原因测试"} if status == "banned" else None  # 只给被封禁的账号提供具体原因
            with patch.object(web_auth.security, "verify_password", return_value=True):  # 模拟用户已经输对密码
                reply = self.client.post("/login", data=dict(self.form, password="password"))  # 提交密码登录请求
            self.assertEqual(reply.status_code, 403)  # 两种状态都不允许登录
            self.assertIn("封禁原因测试" if status == "banned" else "停用", reply.text)  # 通过密码验证后可以看到具体原因
            public = self.client.post("/login/send-code", data=self.form)  # 再从公开入口直接申请发码
            self.assertNotIn("封禁原因测试", public.text)  # 公开页面不能泄露封禁原因
            self.db.issue_email_code.assert_not_called()  # 不应为受限账号生成验证码
            self.send.assert_not_called()  # 也不应发出邮件

    def test_direct_login_and_failed_delivery(self):  # 检查发码失败后能否重试并直接登录
        self.send.return_value = (False, "邮件发送失败")  # 让第一次发送失败
        response = self.client.post("/login/send-code", data=self.form)  # 直接请求登录验证码
        self.assertIn("邮件发送失败", response.text)  # 应提示用户发送失败
        self.db.mark_email_code_used.assert_called_once_with(7)  # 没送出去的验证码应立即作废
        self.finish.assert_not_called()  # 发码失败不应完成登录
        self.send.return_value = (True, "ok")  # 恢复正常发件
        self.client.post("/login/send-code", data=self.form)  # 重新申请验证码
        self.client.post("/login", data=dict(self.form, mode="code", code="012345"))  # 用新收到的验证码直接登录
        self.finish.assert_called_once()  # 确认这次登录成功

    def test_registration_sends_separate_code(self):  # 检查注册和登录使用不同用途的验证码
        self.db.get_account_by_email.return_value = None  # 模拟邮箱尚未注册
        with patch.object(web_auth.security, "hash_password", return_value="hash"):  # 用固定摘要替代真实密码计算
            response = self.client.post("/register", data=dict(self.form, password="password"))  # 提交注册表单
        self.assertIn("发件服务器已接受", response.text)  # 页面只提示发件服务器接受了邮件
        self.send.assert_called_once_with(self.form["email"], "012345", "register")  # 核对发送的是注册验证码
        self.db.create_account.assert_not_called()  # 邮箱确认前不应创建正式账号

    def test_pending_registration_does_not_claim_login_code_delivered(self):  # 检查尚未注册完成时的登录提示
        self.db.get_account_by_email.return_value = None  # 查不到正式账号
        response = self.client.post("/login/send-code", data=self.form)  # 尝试请求登录验证码
        self.assertIn("先返回注册页", response.text)  # 应引导用户先完成注册
        self.send.assert_not_called()  # 这一步不能真的发送登录邮件


class SmtpTests(unittest.TestCase):  # 单独检查发件服务器和邮件格式
    def test_qq_binding_checks_auth_before_saving(self):  # 确认 QQ 邮箱通过认证后才保存凭据
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))  # 给加密配置准备临时目录
        self.enterContext(patch.multiple(config, BASE_DIR=folder, _ENC={}, SMTP_USER="", SMTP_PASSWORD="",  # 清空测试用的邮箱账号和凭据
                                         SMTP_PORT=587, SMTP_HOST=""))  # 用非默认端口检查绑定后是否正确切换
        self.enterContext(patch.object(mailer.os, "getenv", return_value=None))  # 排除机器上的发件环境变量
        self.enterContext(patch.object(config.crypto_util, "encrypt", return_value="encrypted"))  # 用固定密文检查文件内容
        smtp = self.enterContext(patch.object(mailer.smtplib, "SMTP_SSL"))  # 拦截与邮件服务器的真实连接
        server = smtp.return_value.__enter__.return_value  # 取得连接后用来登录和发件的对象
        server.login.side_effect = mailer.smtplib.SMTPAuthenticationError(535, b"failed")  # 模拟邮件服务器拒绝授权码
        self.assertFalse(mailer.bind_qq("test@qq.com", "testsecret")[0])  # 认证失败时不能绑定
        path = folder / "secrets.enc"  # 定位本地加密配置文件
        self.assertFalse(path.exists())  # 失败后文件不应出现
        server.login.side_effect = None  # 恢复成功的认证场景
        self.assertTrue(mailer.bind_qq("test@qq.com", "testsecret")[0])  # 再次绑定应成功
        self.assertEqual(smtp.call_args.args, ("smtp.qq.com", 465))  # 核对 QQ 邮箱加密连接的主机和端口
        self.assertEqual(json.loads(path.read_text())["SMTP_PASSWORD"], "encrypted")  # 落盘的是密文
        self.assertTrue(mailer.send_code("user@example.org", "123456", "login")[0])  # 绑定成功后应能发送登录验证码
        server.starttls.assert_not_called()  # 已建立加密连接，不必再升级协议
        self.assertEqual(server.sendmail.call_args.args[1], ["user@example.org"])  # 检查实际收件人列表
        raw = server.sendmail.call_args.args[2]  # 拿到待发邮件的原始字节
        message = BytesParser(policy=policy.default).parsebytes(raw)  # 按标准邮件格式解析正文和头部
        self.assertTrue(message["Date"])  # 邮件里应带发送时间
        self.assertTrue(message["Message-ID"])  # 也要有唯一消息编号
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))  # 检查是否存在单独的换行符
        for subtype in ("plain", "html"):  # 分别读取纯文本和网页格式的正文
            self.assertIn("123456", message.get_body((subtype,)).get_content())  # 两种格式都应能找到验证码
