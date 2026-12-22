"""模拟登录设备、邮件和数据库，仅验证当前账户的自助操作。"""  # 用模拟服务检查用户在自己的账号下能做哪些操作
import os  # 读取系统目录和环境设置
import sys  # 取得当前解释器和启动参数
import tempfile  # 把用例写出的文件放在临时目录
import unittest  # 组织测试并核对预期结果
from datetime import datetime, timedelta  # 计算授权期限和时间差
from pathlib import Path  # 拼接本机的文件和目录路径
from unittest.mock import Mock, patch  # 模拟外部依赖并记录调用

os.environ['QT_QPA_PLATFORM'] = 'offscreen'  # 给测试进程指定独立的运行环境
root = Path(__file__).resolve().parents[1]  # 把项目根目录转成可以拼接和检查的本地路径
sys.path[:0] = [str(root / 'client'), str(root / 'server-api')]  # 在当前项目中查找被测模块，避免导入其他安装版本

from flask import Flask  # 创建测试用的 Flask 应用
from PyQt5.QtCore import Qt  # 使用界面事件、信号和定时器等基础功能
from PyQt5.QtTest import QTest  # 模拟用户操作并等待界面响应
from PyQt5.QtWidgets import QApplication, QLabel, QPushButton  # 准备这个窗口需要的
from routes import api, web_auth  # 加载客户端接口和网页登录路由

with tempfile.TemporaryDirectory() as folder, patch('app.paths.data_dir', return_value=Path(folder)):  # 把应用数据放进临时目录
    from app import settings  # 使用客户端的设置读写逻辑
    from app.api import ApiError, ServerAPI  # 使用客户端的请求和错误处理接口
    from app.ui.main_window import MainWindow  # 加载客户端主窗口，供后面的操作使用

ACCOUNT = dict(id=42, username='示例用户', email='demo@example.invalid', status='active')  # 用虚构账号测试登录后的操作
PLAN = dict(status='active', plan='month', code_tail='A7K9', days_left=28, expires_at='2027-01-18',  # 准备一张还剩 28 天的月卡
            card_providers=['deepseek'])  # 指定测试卡可以使用的模型厂商


class AccountApiTests(unittest.TestCase):  # 用模拟账号测试服务端的自助操作
    def setUp(self):  # 给当前用例准备接口和数据库替身
        app = Flask(__name__)  # 为账号接口单独创建 Flask 应用
        app.testing = True  # 把testing标记为开启
        app.register_blueprint(api.bp)  # 只接入测试需要的接口路由
        self.client = app.test_client()  # 在进程内模拟客户端，不用联网
        self.db = self.enterContext(patch.object(api, 'db'))  # 用测试数据代替真实数据库
        self.enterContext(patch.object(web_auth, 'db', self.db))  # 用测试数据代替真实数据库
        self.mail = self.enterContext(patch.object(web_auth, 'mailer'))  # 模拟邮件服务，避免真的发送邮件
        self.enterContext(patch.object(api, 'verify_token', return_value=dict(sub=42, jti='j', dev='pc')))  # 模拟登录令牌校验，便于单独检查接口权限
        self.enterContext(patch.object(api, 'sign_envelope', side_effect=lambda data: data))  # 让测试可以直接检查接口返回的数据
        self.db.get_account.return_value = ACCOUNT  # 模拟按登录身份查询到的当前账号
        self.db.expire_ban_if_needed.return_value = ACCOUNT  # 让测试账号通过封禁状态检查
        self.db.ban_payload.return_value = None  # 模拟账号未被封禁
        self.db.session_valid.return_value = True  # 让当前会话通过登录检查
        self.db.get_email_code.return_value = dict(id=3, code='012345', attempts=0,  # 准备一条尚未输错过的注销验证码记录
                                                  expires_at=datetime.now() + timedelta(minutes=1))  # 给模拟验证码设定有效期限
        self.db.bump_email_code_attempts.return_value = 1  # 为输错验证码时的计数逻辑准备返回值
        self.db.consume_email_code.return_value = True  # 默认允许核销验证码
        self.db.delete_account.return_value = True  # 默认让模拟数据库成功删除账号
        self.headers = {'Authorization': 'Bearer fake', 'X-Device-Id': 'pc'}  # 用模拟登录凭据构造请求头
        self.body = dict(code='012345', confirmed=True, confirm_text='注销', id=88, email='other@example.invalid')  # 故意带上别人的账号信息，检查接口是否仍以登录身份为准

    def post(self, endpoint='delete', **values):  # 模拟客户端提交账号操作
        return self.client.post('/api/v1/account/' + endpoint, headers=self.headers,  # 向指定的账号接口提交测试请求
                                json={**self.body, **values})  # 在一份基础请求上只替换本轮要检查的字段

    def test_auth_required_before_mail_and_deletion(self):  # 没有登录凭据时不能发送验证码或删除账号
        for endpoint in ('delete', 'delete-code'):  # 发信和注销两个接口都需要先验证身份
            self.headers = {}  # 清空请求头
            self.assertEqual(self.post(endpoint).status_code, 401)  # 未登录时要求先登录
            self.headers = {'Authorization': 'Bearer fake', 'X-Device-Id': 'other'}  # 改用不能通过验证的登录信息再试一次
            self.assertEqual(self.post(endpoint).get_json()['code'], 'device_mismatch')  # 设备不匹配时返回对应的错误码
        self.db.delete_account.assert_not_called()  # 身份检查失败时不能注销账号
        self.mail.send_code.assert_not_called()  # 也不能往邮箱发验证码

    def test_delivery_only_to_logged_in_address_and_failed_send_revoked(self):  # 只给当前账号发信，发信失败时验证码应当失效
        self.mail.configured.return_value = False  # 先模拟没有配置邮件服务的情况
        self.assertEqual(self.post('delete-code').status_code, 400)  # 邮件服务没配好时拒绝发码
        self.db.issue_email_code.assert_not_called()  # 发送条件不满足就不生成验证码
        self.mail.configured.return_value = True  # 接下来检查邮件服务已配置但发信失败的情况
        self.db.issue_email_code.return_value = (3, '012345')  # 模拟服务端签发一条注销专用验证码
        self.mail.send_code.return_value = (False, '发送失败')  # 先模拟邮件服务没有发信成功
        self.assertEqual(self.post('delete-code').status_code, 400)  # 邮件投递失败时告诉用户发送失败
        self.db.mark_email_code_used.assert_called_once_with(3)  # 把没能送达的验证码作废
        self.mail.send_code.return_value = (True, '')  # 再让邮件服务返回成功，核对两种路径的区别
        result = self.post('delete-code')  # 提交一份测试表单，记下返回结果
        self.assertEqual(result.status_code, 200)  # 成功发出验证码后请求才算成功
        self.assertNotIn('012345', result.get_data(as_text=True))  # 接口响应不能包含验证码明文
        self.mail.send_code.assert_called_with(ACCOUNT['email'], '012345', 'delete')  # 只往登录账号自己的邮箱发信

    def test_requires_both_confirmations_then_valid_unused_otp(self):  # 确认信息齐全且验证码仍有效时才允许注销
        for change in [dict(confirmed=1), dict(confirm_text='删除'), dict(confirmed=False)]:  # 分别测试确认标记和手动确认文字不完整的情况
            self.assertEqual(self.post(**change).get_json()['code'], 'confirmation_required')  # 缺少勾选或手动确认时提示确认不完整
        self.db.get_email_code.assert_not_called()  # 确认步骤没做完时不查询验证码
        for code in ('', None, '123456', '0000', '０１２３４５'):  # 检查空值、类型错误和长度错误的验证码
            self.assertEqual(self.post(code=code).status_code, 400)  # 输入的验证码不对时拒绝注销
        self.db.consume_email_code.assert_not_called()  # 输错时不消耗正确的验证码
        self.db.consume_email_code.return_value = False  # 模拟验证码已不能使用
        self.assertEqual(self.post().status_code, 400)  # 验证码未能核销时中止注销
        self.db.delete_account.assert_not_called()  # 核销失败不能删除账号
        self.db.consume_email_code.return_value = True  # 恢复正常的验证码核销流程
        self.assertEqual(self.post().get_json()['data'], {'deleted': True})  # 注销成功后返回删除标记
        self.db.get_email_code.assert_called_with(ACCOUNT['email'], 'delete')  # 按登录账号的邮箱查找注销验证码
        self.db.delete_account.assert_called_once_with(42)  # 只能删除当前登录的账号

    def test_english_delete_still_needs_confirmation_and_single_use_code(self):  # 英文界面同样需要确认和未使用过的验证码
        self.assertEqual(self.post(confirm_text='DELETE', confirmed=False).status_code, 400)  # 只填英文确认词还不够，仍要勾选确认
        self.assertEqual(self.post(confirm_text='DELETE', code='123456').status_code, 400)  # 填了英文确认词也不能跳过验证码检查
        self.db.delete_account.assert_not_called()  # 校验不通过时账号要保留
        self.db.consume_email_code.return_value = True  # 这次允许核销正确的验证码
        self.assertEqual(self.post(confirm_text='DELETE').status_code, 200)  # 英文确认词和验证码都正确时允许注销
        self.db.delete_account.assert_called_once_with(42)  # 同一账号只删除一次

    def test_expired_or_locked_code(self):  # 过期或尝试次数用尽的验证码都应被拒绝
        row = self.db.get_email_code.return_value  # 取出测试用的那条验证码记录
        row['expires_at'] = datetime.now() - timedelta(seconds=3)  # 改成过去的时间，模拟收到了一封过期邮件
        self.assertEqual(self.post().status_code, 400)  # 过期验证码不能用于注销
        row.update(expires_at=datetime.now() + timedelta(seconds=60), attempts=api.config.EMAIL_CODE_MAX_ATTEMPTS)  # 给当前行刷新
        self.assertEqual(self.post().status_code, 400)  # 输错次数达到上限后不能继续用这个码
        self.db.consume_email_code.assert_not_called()  # 失效的验证码不能核销
        self.db.delete_account.assert_not_called()  # 两种情况下都要保留账号


class DesktopAccountTests(unittest.TestCase):  # 在桌面窗口中验证设置和账户操作
    @classmethod  # 这项准备工作由整组测试共用
    def setUpClass(cls):  # 复用 Qt 的事件循环
        cls.app = QApplication.instance() or QApplication([])  # 复用已有的 Qt 应用来运行窗口测试
        cls.app.setQuitOnLastWindowClosed(False)  # 允许一个用例关闭窗口后继续运行其他用例

    def setUp(self):  # 准备模拟登录结果和桌面窗口
        self.enterContext(patch('app.settings.load', side_effect=lambda: dict(settings.DEFAULTS)))  # 让窗口读取预先准备的设置
        self.enterContext(patch('app.settings.save'))  # 拦下设置写入，保留用户原来的配置
        self.enterContext(patch('app.keystore.load_keys', return_value={}))  # 测试时不读取本机密钥
        self.enterContext(patch('app.keystore.get_key', return_value=''))  # 读取测试密钥，不使用本机保存的密钥
        self.enterContext(patch('app.sessions.list_sessions', return_value=[]))  # 用空会话列表启动主窗口
        self.clear = self.enterContext(patch('app.registry_store.clear_tokens'))  # 记录清理登录信息的调用，保留本机真实凭据
        self.api = Mock(spec=ServerAPI)  # 用模拟对象代替真正的服务接口
        self.api.refresh_token = 'fake'  # 把刷新令牌设为“fake”
        self.win = MainWindow(self.api, dict(account=ACCOUNT, license=PLAN), dict(settings.DEFAULTS))  # 使用模拟登录数据创建主窗口
        self.win.session_timer.stop()  # 停止session_timer
        self.addCleanup(self.win.close)  # 用例结束时自动清理主窗口
        self.win.show()  # 显示主窗口
        self.app.processEvents()  # 让 Qt 处理当前排队的信号和界面刷新

    def wait_reply(self, panel):  # 等待后台请求完成，让界面有机会处理信号
        for _ in range(100):  # 最多轮询一百次，避免请求卡住时测试一直等待
            if not panel.busy:  # 面板解除忙碌状态就表示已经收到回复
                return  # 请求完成后就不用再等界面刷新
            QTest.qWait(10)  # 给后台操作和窗口事件留出处理时间
        self.fail('账户请求未完成')  # 超过等待时间后明确报告是哪一步卡住了

    def test_live_language_switch_and_save(self):  # 切换语言应立即生效，并能保存到本机
        from app.i18n import set_language  # 按当前界面语言显示提示
        self.addCleanup(set_language, 'zh-CN')  # 测试结束后恢复中文界面
        self.win.input.setPlainText('工作目录')  # 给输入框写入纯文本
        self.win.account['username'] = '设置'  # 准备一个切换语言后也不能被翻译的用户名称
        self.win.languages.button(1).click()  # 点击主界面上的语言按钮
        self.assertEqual(self.win.settings['language'], 'en')  # 切换后把英文选项记到设置里
        self.assertEqual(self.win.work_mode_btn.text(), 'Work')  # 工作模式按钮马上显示英文
        self.assertEqual(self.win.promo_value.text(), '28 days left')  # 剩余天数要换成英文说法
        self.assertIn('How can I help today?', self.win.chat.toPlainText())  # 聊天区的欢迎语也要跟着切换
        self.assertEqual(self.win.input.toPlainText(), '工作目录')  # 草稿里的中文不参与翻译
        self.win._open_settings()  # 打开设置中的指定栏目
        panel = self.win.settings_panel  # 找到刚刚打开的设置页面
        self.assertIn('设置', [w.text() for w in panel.findChildren(QLabel)])  # 检查设置面板里的标题文字
        self.assertEqual(panel.license_plan.text(), 'Monthly pass · 28 days left')  # 套餐名称和剩余天数都用英文
        panel.remove.click()  # 模拟用户点击移除按钮
        panel.proceed.click()  # 模拟用户点击下一步按钮
        panel.code.setText('012345')  # 让验证码显示“012345”
        self.assertFalse(panel.final_delete.isEnabled())  # 只填验证码还不能注销
        panel.confirmation.setText('DELETE')  # 让确认文字显示“DELETE”
        self.assertTrue(panel.final_delete.isEnabled())  # 补齐英文确认词后才允许提交
        panel.search.setText('language')  # 让搜索框显示“language”
        panel.nav['general'].click()  # 模拟用户点击导航
        self.assertEqual(panel.section, 'general')  # 搜索后可以进入通用设置
        self.assertEqual(panel.language.checkedId(), 1)  # 语言选项要和主窗口保持一致
        panel.language.button(0).click()  # 从设置里切回另一种界面语言
        with patch('app.keystore.save_keys'):  # 保存语言设置时不要写入真实密钥
            panel._save()  # 模拟用户确认保存，检查写入的选项
        self.assertEqual(self.win.work_mode_btn.text(), '工作')  # 保存中文设置后刷新主窗口按钮
        self.assertEqual(self.win.input.toPlainText(), '工作目录')  # 用户自己写的内容仍保留原样

    def test_login_language_persists_and_keeps_version_state(self):  # 登录页换语言后应保留版本检查状态
        from app.i18n import set_language  # 按当前界面语言显示提示
        from app.ui.login_window import LoginWindow  # 登录时显示这个窗口
        self.addCleanup(set_language, 'zh-CN')  # 测试结束后恢复中文界面
        with patch.object(LoginWindow, '_startup_check'):  # 接管启动检查，避免访问外部服务
            login = LoginWindow(dict(settings.DEFAULTS, language='en'))  # 创建测试登录页，跳过实际联网
        self.addCleanup(login.close)  # 用例结束时自动清理登录窗口
        self.assertEqual(login.title.text(), 'Sign in')  # 登录页标题要跟随已保存的语言
        login._on_version_failed('offline')  # 模拟版本查询失败时已经显示的提示
        login.languages.button(0).click()  # 切换语言后保留原有的失败状态
        self.assertEqual(login.update_btn.text(), '重新检查版本')  # 切回中文时保留重新检查的入口
        login.languages.button(1).click()  # 切回去时仍然应当能看见正确的提示
        self.assertEqual(login.update_btn.text(), 'Check again')  # 切换到英文后更新按钮文案
        self.assertIn('Unable to check', login.update_label.text())  # 检查失败的说明也要切换成英文
        settings.save.assert_called_with(login.settings)  # 把登录页选中的语言写入设置

    def test_settings_navigation_draft_and_search(self):  # 检查栏目导航、未保存的修改和设置搜索
        self.assertEqual(self.win.theme, 'dark')  # 首次打开时使用深色主题
        self.win.input.setPlainText('先不发送')  # 给输入框写入纯文本
        for title in ['设置', '用户账户信息']:  # 分别测试头像菜单里的两个设置入口
            self.win._toggle_user_menu()  # 先展开用户菜单
            next(b for b in self.win.user_menu.findChildren(QPushButton) if b.text() == title).click()  # 按当前要检查的入口名称找到按钮并点击
            panel = self.win.settings_panel  # 取出实际打开的面板检查默认栏目
            self.assertEqual(panel.section, 'account')  # 从账号入口进入后直接显示账号资料
            self.assertFalse(self.win.splitter.isVisible())  # 进入设置后暂时隐藏主聊天区
            fields = [w.text() for w in panel.findChildren(QLabel)]  # 收集页面上显示出来的账户字段
            self.assertIn(ACCOUNT['username'], fields)  # 核对页面上的用户名
            self.assertIn(ACCOUNT['email'], fields)  # 核对当前登录邮箱
            self.assertIn('月卡 · 剩余 28 天', fields)  # 月卡信息要写明剩余天数
            panel.search.setText('工作目录')  # 让搜索框显示“工作目录”
            self.assertTrue(panel.nav['general'].isVisible())  # 搜索命中的通用设置保留显示
            self.assertTrue(panel.nav['keys'].isHidden())  # 隐藏不匹配的密钥选项
            panel.back.click()  # 模拟用户点击返回按钮
            self.assertEqual(self.win.input.toPlainText(), '先不发送')  # 离开设置后保留之前的草稿

    def test_both_license_entries_redeem_in_place(self):  # 两个兑换入口都应原地更新授权状态
        new = dict(PLAN, days_left=365, plan='year', code_tail='W2J5')  # 模拟兑换到一张新年卡
        self.api.redeem_card.return_value = {'license': new, 'message': '兑换成功'}  # 模拟服务器返回已经兑换的新套餐
        with patch('app.ui.main_window.QDesktopServices.openUrl') as external:  # 监测窗口有没有尝试打开外部链接
            QTest.mouseClick(self.win.promo, Qt.LeftButton)  # 模拟用户点击授权提示
            self.assertEqual(self.win.settings_panel.section, 'license')  # 从主窗口入口直接打开套餐页
            self.win.settings_panel.back.click()  # 模拟用户点击返回按钮
            self.win._toggle_user_menu()  # 通过头像菜单检查另一个兑换入口
            next(b for b in self.win.user_menu.findChildren(QPushButton) if '兑换卡密' in b.text()).click()  # 按名称点击用户菜单里的对应选项
            panel = self.win.settings_panel  # 拿到这次打开的卡密页面
            self.assertEqual(panel.section, 'license')  # 从另一个入口也要进入同一个页面
            panel.card.setText(' DEMO ')  # 故意在卡密前后留空格，检查兑换前是否会去掉
            panel.redeem.click()  # 模拟用户点击卡密兑换
            self.wait_reply(panel)  # 等兑换结果写回界面再核对
            self.api.redeem_card.assert_called_once_with('DEMO')  # 去掉首尾空格后只兑换一次
            self.assertIn('年卡', panel.plan.text())  # 兑换后显示年卡
            self.assertEqual(panel.card_tail.text(), '••••-W2J5')  # 账号页只显示新卡的后四位
            self.assertEqual(panel.license_tail.text(), '••••-W2J5')  # 套餐页也显示相同的尾号
            self.assertEqual(self.win.promo_tail.text(), '••••-W2J5')  # 侧栏同步更新掩码和尾号
            self.assertIn('••••-W2J5', self.win.menu_plan_title.text())  # 账号菜单也要换掉旧尾号
            self.assertEqual(self.win.license, new)  # 主窗口保存接口返回的新授权
            self.assertIn('365', self.win.menu_plan_value.text())  # 菜单显示新套餐的剩余天数
            external.assert_not_called()  # 兑换过程不需要打开浏览器

    def test_tail_visibility_and_refresh(self):  # 检查卡密尾号在不同授权状态下是否正确显示
        self.win._open_settings()  # 打开设置中的指定栏目
        panel = self.win.settings_panel  # 打开面板后检查账号和授权两处的卡密尾号
        for status in ('active', 'expired', 'banned'):  # 逐个检查不同授权状态下的尾号显示
            self.win._update_license(dict(PLAN, status=status))  # 把最新授权显示到侧栏和账户页
            self.assertEqual(panel.card_tail.text(), '••••-A7K9')  # 有卡密时只露出最后四位
            self.assertEqual(panel.license_tail.text(), panel.card_tail.text())  # 两个页面应显示同一尾号
        for info in ({'status': 'none'}, dict(PLAN, status='revoked'),  # 准备没有授权或尾号不合法的记录
                     dict(PLAN, code_tail='AIA-ABCD-EFGH-WXYZ-A7K9'), {'status': 'active'}):  # 加入一个长度不对的尾号作为对照
            self.win._update_license(info)  # 把最新授权显示到侧栏和账户页
            self.assertEqual(panel.card_tail.text(), '—')  # 没有尾号时账号页用横线占位
            self.assertEqual(panel.license_tail.text(), '—')  # 套餐页也清掉旧尾号
            self.assertTrue(self.win.promo_tail.isHidden())  # 侧栏隐藏空的尾号标签
            self.assertNotIn('A7K9', self.win.menu_plan_title.text())  # 账号菜单不能残留之前的尾号

    def test_admin_extension_refreshes_open_settings_and_sidebar(self):  # 后台加时后已经打开的设置页和侧栏也要更新
        self.win._open_license_page()  # 先打开卡密页面，保持它可见
        self.win.session_timer.start()  # 启动session_timer
        updated = dict(PLAN, days_left=58, expires_at='2027-02-17 12:00:00')  # 模拟管理员给原月卡增加了 30 天
        self.win._handle_session_check('fake', updated)  # 模拟定时检查收到了后台加时后的新状态
        panel = self.win.settings_panel  # 直接检查已打开的面板有没有同步更新
        self.assertIn('58 天', self.win.promo_value.text())  # 后台加时后更新侧栏天数
        self.assertIn('58 天', panel.plan.text())  # 账号页显示加时后的天数
        self.assertIn('58 天', panel.license_plan.text())  # 套餐页也要显示 58 天
        self.assertEqual(panel.license_expiry.text(), updated['expires_at'])  # 套餐详情同步更新到期时间
        self.assertEqual(panel.expiry.text(), updated['expires_at'])  # 账号页显示同一到期时间
        self.assertEqual(self.win.promo_tail.text(), '••••-A7K9')  # 加时不会更换卡密尾号

    def test_delete_requires_warning_code_and_manual_text(self):  # 必须看到警告、收到验证码并手动确认才能提交注销
        self.win._open_settings()  # 打开设置中的指定栏目
        panel = self.win.settings_panel  # 取得当前账户的设置页
        panel.select('verify')  # 尝试直接进入验证页，不能跳过前面的警告
        self.assertEqual(panel.section, 'account')  # 直接跳到验证页时应留在账号页
        panel.remove.click()  # 模拟用户点击移除按钮
        self.assertEqual(panel.section, 'warning')  # 点击注销后先显示风险提示
        panel.proceed.click()  # 模拟用户点击下一步按钮
        self.assertEqual(panel.section, 'verify')  # 确认风险后才进入验证页
        self.api.send_delete_code.return_value = {'message': '已发送'}  # 模拟邮件服务已接收注销验证码
        panel.send_code.click()  # 模拟用户点击发码按钮
        self.wait_reply(panel)  # 等发送请求结束再检查倒计时
        self.assertFalse(panel.send_code.isEnabled())  # 倒计时内不能重复发码
        panel.code.setText('012345')  # 让验证码显示“012345”
        panel.confirmation.setText('删除')  # 让确认文字显示“删除”
        panel.final_delete.click()  # 模拟用户点击最终注销按钮
        self.api.delete_account.assert_not_called()  # 没有完成确认时不要向服务器提交
        panel.confirmation.setText('注销')  # 让确认文字显示“注销”
        self.api.delete_account.side_effect = [ApiError('invalid_code', '验证码错误'), {'deleted': True}]  # 准备注销接口的模拟结果
        panel.final_delete.click()  # 模拟用户点击最终注销按钮
        self.wait_reply(panel)  # 等注销请求结束后再检查提示和控件
        self.assertIn('错误', panel.delete_status.text())  # 在原页面显示注销失败的原因
        self.clear.assert_not_called()  # 注销失败时保留本地登录信息
        panel.nav['account'].click()  # 模拟用户点击导航
        self.assertFalse(panel.code.text() or panel.confirmation.text())  # 离开验证页时清除验证码和确认文字
        panel.remove.click()  # 模拟用户点击移除按钮
        panel.proceed.click()  # 模拟用户点击下一步按钮
        panel.code.setText('111111')  # 让验证码显示“111111”
        panel.confirmation.setText('注销')  # 让确认文字显示“注销”
        ended = Mock()  # 用模拟对象代替真正的ended
        self.win.session_ended.connect(ended)  # 记录注销成功后主窗口发出的退出通知
        panel.final_delete.click()  # 模拟用户点击最终注销按钮
        self.wait_reply(panel)  # 等最后一次回复到达，核对登录是否结束
        self.clear.assert_called_once()  # 注销成功后清理一次本机登录凭据
        self.assertFalse(self.api.refresh_token)  # 不再保留刷新令牌
        ended.assert_called_once()  # 只通知主窗口一次登录已结束

