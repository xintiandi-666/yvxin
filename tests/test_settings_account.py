"""模拟登录设备、邮件和数据库，仅验证当前账户的自助操作。"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / 'client'), str(root / 'server-api')]

from flask import Flask
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLabel, QPushButton
from routes import api, web_auth

with tempfile.TemporaryDirectory() as folder, patch('app.paths.data_dir', return_value=Path(folder)):
    from app import settings
    from app.api import ApiError, ServerAPI
    from app.ui.main_window import MainWindow

ACCOUNT = dict(id=42, username='示例用户', email='demo@example.invalid', status='active')
PLAN = dict(status='active', plan='month', code_tail='A7K9', days_left=28, expires_at='2027-01-18',
            card_providers=['deepseek'])


class AccountApiTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.testing = True
        app.register_blueprint(api.bp)
        self.client = app.test_client()
        self.db = self.enterContext(patch.object(api, 'db'))
        self.enterContext(patch.object(web_auth, 'db', self.db))
        self.mail = self.enterContext(patch.object(web_auth, 'mailer'))
        self.enterContext(patch.object(api, 'verify_token', return_value=dict(sub=42, jti='j', dev='pc')))
        self.enterContext(patch.object(api, 'sign_envelope', side_effect=lambda data: data))
        self.db.get_account.return_value = ACCOUNT
        self.db.expire_ban_if_needed.return_value = ACCOUNT
        self.db.ban_payload.return_value = None
        self.db.session_valid.return_value = True
        self.db.get_email_code.return_value = dict(id=3, code='012345', attempts=0,
                                                  expires_at=datetime.now() + timedelta(minutes=1))
        self.db.bump_email_code_attempts.return_value = 1
        self.db.consume_email_code.return_value = True
        self.db.delete_account.return_value = True
        self.headers = {'Authorization': 'Bearer fake', 'X-Device-Id': 'pc'}
        self.body = dict(code='012345', confirmed=True, confirm_text='注销', id=88, email='other@example.invalid')

    def post(self, endpoint='delete', **values):
        return self.client.post('/api/v1/account/' + endpoint, headers=self.headers,
                                json={**self.body, **values})

    def test_auth_required_before_mail_and_deletion(self):
        for endpoint in ('delete', 'delete-code'):
            self.headers = {}
            self.assertEqual(self.post(endpoint).status_code, 401)
            self.headers = {'Authorization': 'Bearer fake', 'X-Device-Id': 'other'}
            self.assertEqual(self.post(endpoint).get_json()['code'], 'device_mismatch')
        self.db.delete_account.assert_not_called()
        self.mail.send_code.assert_not_called()

    def test_delivery_only_to_logged_in_address_and_failed_send_revoked(self):
        self.mail.configured.return_value = False
        self.assertEqual(self.post('delete-code').status_code, 400)
        self.db.issue_email_code.assert_not_called()
        self.mail.configured.return_value = True
        self.db.issue_email_code.return_value = (3, '012345')
        self.mail.send_code.return_value = (False, '发送失败')
        self.assertEqual(self.post('delete-code').status_code, 400)
        self.db.mark_email_code_used.assert_called_once_with(3)
        self.mail.send_code.return_value = (True, '')
        result = self.post('delete-code')
        self.assertEqual(result.status_code, 200)
        self.assertNotIn('012345', result.get_data(as_text=True))
        self.mail.send_code.assert_called_with(ACCOUNT['email'], '012345', 'delete')

    def test_requires_both_confirmations_then_valid_unused_otp(self):
        for change in [dict(confirmed=1), dict(confirm_text='删除'), dict(confirmed=False)]:
            self.assertEqual(self.post(**change).get_json()['code'], 'confirmation_required')
        self.db.get_email_code.assert_not_called()
        for code in ('', None, '123456', '0000', '０１２３４５'):
            self.assertEqual(self.post(code=code).status_code, 400)
        self.db.consume_email_code.assert_not_called()
        self.db.consume_email_code.return_value = False
        self.assertEqual(self.post().status_code, 400)
        self.db.delete_account.assert_not_called()
        self.db.consume_email_code.return_value = True
        self.assertEqual(self.post().get_json()['data'], {'deleted': True})
        self.db.get_email_code.assert_called_with(ACCOUNT['email'], 'delete')
        self.db.delete_account.assert_called_once_with(42)

    def test_english_delete_still_needs_confirmation_and_single_use_code(self):
        self.assertEqual(self.post(confirm_text='DELETE', confirmed=False).status_code, 400)
        self.assertEqual(self.post(confirm_text='DELETE', code='123456').status_code, 400)
        self.db.delete_account.assert_not_called()
        self.db.consume_email_code.return_value = True
        self.assertEqual(self.post(confirm_text='DELETE').status_code, 200)
        self.db.delete_account.assert_called_once_with(42)

    def test_expired_or_locked_code(self):
        row = self.db.get_email_code.return_value
        row['expires_at'] = datetime.now() - timedelta(seconds=3)
        self.assertEqual(self.post().status_code, 400)
        row.update(expires_at=datetime.now() + timedelta(seconds=60), attempts=api.config.EMAIL_CODE_MAX_ATTEMPTS)
        self.assertEqual(self.post().status_code, 400)
        self.db.consume_email_code.assert_not_called()
        self.db.delete_account.assert_not_called()


class DesktopAccountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.enterContext(patch('app.settings.load', side_effect=lambda: dict(settings.DEFAULTS)))
        self.enterContext(patch('app.settings.save'))
        self.enterContext(patch('app.keystore.load_keys', return_value={}))
        self.enterContext(patch('app.keystore.get_key', return_value=''))
        self.enterContext(patch('app.sessions.list_sessions', return_value=[]))
        self.clear = self.enterContext(patch('app.registry_store.clear_tokens'))
        self.api = Mock(spec=ServerAPI)
        self.api.refresh_token = 'fake'
        self.win = MainWindow(self.api, dict(account=ACCOUNT, license=PLAN), dict(settings.DEFAULTS))
        self.win.session_timer.stop()
        self.addCleanup(self.win.close)
        self.win.show()
        self.app.processEvents()

    def wait_reply(self, panel):
        for _ in range(100):
            if not panel.busy:
                return
            QTest.qWait(10)
        self.fail('账户请求未完成')

    def test_live_language_switch_and_save(self):
        from app.i18n import set_language
        self.addCleanup(set_language, 'zh-CN')
        self.win.input.setPlainText('工作目录')
        self.win.account['username'] = '设置'
        self.win.languages.button(1).click()
        self.assertEqual(self.win.settings['language'], 'en')
        self.assertEqual(self.win.work_mode_btn.text(), 'Work')
        self.assertEqual(self.win.promo_value.text(), '28 days left')
        self.assertIn('How can I help today?', self.win.chat.toPlainText())
        self.assertEqual(self.win.input.toPlainText(), '工作目录')
        self.win._open_settings()
        panel = self.win.settings_panel
        self.assertIn('设置', [w.text() for w in panel.findChildren(QLabel)])
        self.assertEqual(panel.license_plan.text(), 'Monthly pass · 28 days left')
        panel.remove.click()
        panel.proceed.click()
        panel.code.setText('012345')
        self.assertFalse(panel.final_delete.isEnabled())
        panel.confirmation.setText('DELETE')
        self.assertTrue(panel.final_delete.isEnabled())
        panel.search.setText('language')
        panel.nav['general'].click()
        self.assertEqual(panel.section, 'general')
        self.assertEqual(panel.language.checkedId(), 1)
        panel.language.button(0).click()
        with patch('app.keystore.save_keys'):
            panel._save()
        self.assertEqual(self.win.work_mode_btn.text(), '工作')
        self.assertEqual(self.win.input.toPlainText(), '工作目录')

    def test_login_language_persists_and_keeps_version_state(self):
        from app.i18n import set_language
        from app.ui.login_window import LoginWindow
        self.addCleanup(set_language, 'zh-CN')
        with patch.object(LoginWindow, '_startup_check'):
            login = LoginWindow(dict(settings.DEFAULTS, language='en'))
        self.addCleanup(login.close)
        self.assertEqual(login.title.text(), 'Sign in')
        login._on_version_failed('offline')
        login.languages.button(0).click()
        self.assertEqual(login.update_btn.text(), '重新检查版本')
        login.languages.button(1).click()
        self.assertEqual(login.update_btn.text(), 'Check again')
        self.assertIn('Unable to check', login.update_label.text())
        settings.save.assert_called_with(login.settings)

    def test_settings_navigation_draft_and_search(self):
        self.assertEqual(self.win.theme, 'dark')
        self.win.input.setPlainText('先不发送')
        for title in ['设置', '用户账户信息']:
            self.win._toggle_user_menu()
            next(b for b in self.win.user_menu.findChildren(QPushButton) if b.text() == title).click()
            panel = self.win.settings_panel
            self.assertEqual(panel.section, 'account')
            self.assertFalse(self.win.splitter.isVisible())
            fields = [w.text() for w in panel.findChildren(QLabel)]
            self.assertIn(ACCOUNT['username'], fields)
            self.assertIn(ACCOUNT['email'], fields)
            self.assertIn('月卡 · 剩余 28 天', fields)
            panel.search.setText('工作目录')
            self.assertTrue(panel.nav['general'].isVisible())
            self.assertTrue(panel.nav['keys'].isHidden())
            panel.back.click()
            self.assertEqual(self.win.input.toPlainText(), '先不发送')

    def test_both_license_entries_redeem_in_place(self):
        new = dict(PLAN, days_left=365, plan='year', code_tail='W2J5')
        self.api.redeem_card.return_value = {'license': new, 'message': '兑换成功'}
        with patch('app.ui.main_window.QDesktopServices.openUrl') as external:
            QTest.mouseClick(self.win.promo, Qt.LeftButton)
            self.assertEqual(self.win.settings_panel.section, 'license')
            self.win.settings_panel.back.click()
            self.win._toggle_user_menu()
            next(b for b in self.win.user_menu.findChildren(QPushButton) if '兑换卡密' in b.text()).click()
            panel = self.win.settings_panel
            self.assertEqual(panel.section, 'license')
            panel.card.setText(' DEMO ')
            panel.redeem.click()
            self.wait_reply(panel)
            self.api.redeem_card.assert_called_once_with('DEMO')
            self.assertIn('年卡', panel.plan.text())
            self.assertEqual(panel.card_tail.text(), '••••-W2J5')
            self.assertEqual(panel.license_tail.text(), '••••-W2J5')
            self.assertEqual(self.win.promo_tail.text(), '••••-W2J5')
            self.assertIn('••••-W2J5', self.win.menu_plan_title.text())
            self.assertEqual(self.win.license, new)
            self.assertIn('365', self.win.menu_plan_value.text())
            external.assert_not_called()

    def test_tail_visibility_and_refresh(self):
        self.win._open_settings()
        panel = self.win.settings_panel
        for status in ('active', 'expired', 'banned'):
            self.win._update_license(dict(PLAN, status=status))
            self.assertEqual(panel.card_tail.text(), '••••-A7K9')
            self.assertEqual(panel.license_tail.text(), panel.card_tail.text())
        for info in ({'status': 'none'}, dict(PLAN, status='revoked'),
                     dict(PLAN, code_tail='AIA-ABCD-EFGH-WXYZ-A7K9'), {'status': 'active'}):
            self.win._update_license(info)
            self.assertEqual(panel.card_tail.text(), '—')
            self.assertEqual(panel.license_tail.text(), '—')
            self.assertTrue(self.win.promo_tail.isHidden())
            self.assertNotIn('A7K9', self.win.menu_plan_title.text())

    def test_admin_extension_refreshes_open_settings_and_sidebar(self):
        self.win._open_license_page()
        self.win.session_timer.start()
        updated = dict(PLAN, days_left=58, expires_at='2027-02-17 12:00:00')
        self.win._handle_session_check('fake', updated)
        panel = self.win.settings_panel
        self.assertIn('58 天', self.win.promo_value.text())
        self.assertIn('58 天', panel.plan.text())
        self.assertIn('58 天', panel.license_plan.text())
        self.assertEqual(panel.license_expiry.text(), updated['expires_at'])
        self.assertEqual(panel.expiry.text(), updated['expires_at'])
        self.assertEqual(self.win.promo_tail.text(), '••••-A7K9')

    def test_delete_requires_warning_code_and_manual_text(self):
        self.win._open_settings()
        panel = self.win.settings_panel
        panel.select('verify')
        self.assertEqual(panel.section, 'account')
        panel.remove.click()
        self.assertEqual(panel.section, 'warning')
        panel.proceed.click()
        self.assertEqual(panel.section, 'verify')
        self.api.send_delete_code.return_value = {'message': '已发送'}
        panel.send_code.click()
        self.wait_reply(panel)
        self.assertFalse(panel.send_code.isEnabled())
        panel.code.setText('012345')
        panel.confirmation.setText('删除')
        panel.final_delete.click()
        self.api.delete_account.assert_not_called()
        panel.confirmation.setText('注销')
        self.api.delete_account.side_effect = [ApiError('invalid_code', '验证码错误'), {'deleted': True}]
        panel.final_delete.click()
        self.wait_reply(panel)
        self.assertIn('错误', panel.delete_status.text())
        self.clear.assert_not_called()
        panel.nav['account'].click()
        self.assertFalse(panel.code.text() or panel.confirmation.text())
        panel.remove.click()
        panel.proceed.click()
        panel.code.setText('111111')
        panel.confirmation.setText('注销')
        ended = Mock()
        self.win.session_ended.connect(ended)
        panel.final_delete.click()
        self.wait_reply(panel)
        self.clear.assert_called_once()
        self.assertFalse(self.api.refresh_token)
        ended.assert_called_once()

