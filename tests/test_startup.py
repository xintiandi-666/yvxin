"""Exercise the desktop entry point without using real credentials or desktop windows."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def run_child(directory, mode):
    os.environ.update(APPDATA=str(directory), QT_QPA_PLATFORM='offscreen')
    sys.path.insert(0, str(ROOT / 'client'))
    import main
    from PyQt5.QtCore import QTimer
    from PyQt5.QtWidgets import QApplication
    from PyQt5 import sip
    from app.ui import login_window
    from app import keystore, sessions

    main.SINGLE_INSTANCE_NAME = 'YvxinAgent-test-' + directory.name
    main.activate_window = lambda window: None
    app = QApplication([])
    original_start = main.Controller.start
    api = Mock(refresh_token='')
    payload = dict(account={'email': 'test@example.invalid'}, access_token='a', refresh_token='r')
    api.redeem_ticket.return_value = payload
    api.poll_ticket.return_value = {'ready': True, 'ticket': 'test-ticket'}
    login_window.LoginWindow._startup_check = lambda self: None
    login_window.LoginWindow._api = lambda self: api
    login_window.registry_store = Mock()
    login_window.registry_store.device_name.return_value = 'test'
    login_window.registry_store.device_id.return_value = 'test'
    keystore.load_keys = lambda: {}
    keystore.get_key = lambda name: ''
    sessions.list_sessions = lambda: []
    result = directory / ('started-' + str(os.getpid()))

    def start(controller):
        result.write_text('starting')
        if mode == 'race':
            time.sleep(.35)
        original_start(controller)
        login = controller.login
        login.version_verified = True
        if mode == 'race':
            QTimer.singleShot(1700, app.quit)
            return
        if mode == 'browser':
            with patch.object(login_window.QDesktopServices, 'openUrl', return_value=True):
                login.start_login()
        else:
            login._on_silent_login(payload)

        def check():
            if controller.main is None or not sip.isdeleted(login):
                QTimer.singleShot(20, check)
                return
            assert controller.login is None and controller.main.isVisible()
            assert not any(isinstance(w, main.LoginWindow) for w in app.topLevelWidgets())
            controller.logout()
            again = controller.login
            assert again.isVisible() and controller.main is None
            again.version_verified = True
            again._on_silent_login(payload)
            QTimer.singleShot(50, finish)

        def finish():
            assert controller.login is None and controller.main.isVisible()
            assert sum(w.isVisible() for w in app.topLevelWidgets()) == 1
            result.write_text('passed')
            controller.main.close()

        QTimer.singleShot(50, check)
        QTimer.singleShot(5000, lambda: app.exit(2))

    main.Controller.start = start
    if mode == 'race':
        (directory / ('ready-' + str(os.getpid()))).touch()
        deadline = time.monotonic() + 15
        while not (directory / 'go').exists() and time.monotonic() < deadline:
            time.sleep(.01)
    sys.exit(main._run_instance(app))


class StartupTests(unittest.TestCase):
    def run_group(self, mode, count):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            processes = [subprocess.Popen([sys.executable, '-B', __file__, temp, mode],
                                          cwd=ROOT, stdout=subprocess.DEVNULL)
                         for _ in range(count)]
            try:
                if mode == 'race':
                    deadline = time.monotonic() + 12
                    while len(list(directory.glob('ready-*'))) < count and time.monotonic() < deadline:
                        time.sleep(.02)
                    self.assertEqual(len(list(directory.glob('ready-*'))), count)
                    (directory / 'go').touch()
                for child in processes:
                    self.assertEqual(child.wait(timeout=20), 0)
                starts = list(directory.glob('started-*'))
                self.assertEqual(len(starts), 1)
                if mode != 'race':
                    self.assertEqual(starts[0].read_text(), 'passed')
                self.assertFalse((directory / 'YvxinAgent' / 'desktop.lock').exists())
            finally:
                for child in processes:
                    if child.poll() is None:
                        child.kill()
                        child.wait()

    def test_concurrent_start(self):
        self.run_group('race', 6)

    def test_browser_login_closes_window_and_relogin(self):
        self.run_group('browser', 1)

    def test_silent_login_closes_window_and_relogin(self):
        self.run_group('silent', 1)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[2] in ('race', 'silent', 'browser'):
        run_child(Path(sys.argv[1]), sys.argv[2])
    unittest.main()
