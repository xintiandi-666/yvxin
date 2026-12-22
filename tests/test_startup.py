"""Exercise the desktop entry point without using real credentials or desktop windows."""  # 用模拟登录检查客户端启动，不使用个人凭据
import os  # 读取系统目录和环境设置
from pathlib import Path  # 拼接本机的文件和目录路径
import subprocess  # 用独立进程模拟另一次启动
import sys  # 取得当前解释器和启动参数
import tempfile  # 把用例写出的文件放在临时目录
import time  # 给异步操作设置等待期限
import unittest  # 组织测试并核对预期结果
from unittest.mock import Mock, patch  # 模拟外部依赖并记录调用

ROOT = Path(__file__).resolve().parents[1]  # 把ROOT转成可以拼接和检查的本地路径


def run_child(directory, mode):  # 在独立进程中模拟一次客户端启动
    os.environ.update(APPDATA=str(directory), QT_QPA_PLATFORM='offscreen')  # 给测试进程指定独立的运行环境
    sys.path.insert(0, str(ROOT / 'client'))  # 在当前项目中查找被测模块，避免导入其他安装版本
    import main  # 加载桌面程序入口
    from PyQt5.QtCore import QTimer  # 使用界面事件、信号和定时器等基础功能
    from PyQt5.QtWidgets import QApplication  # 通过 Qt 在任务栏提醒用户
    from PyQt5 import sip  # 判断 Qt 对象有没有被销毁
    from app.ui import login_window  # 加载登录窗口模块
    from app import keystore, sessions  # 从 app 取出这里需要的接口

    main.SINGLE_INSTANCE_NAME = 'YvxinAgent-test-' + directory.name  # 把SINGLE_INSTANCE_NAME设为“YvxinAgent-test-”
    main.activate_window = lambda window: None  # 不让测试窗口抢走真实桌面的焦点
    app = QApplication([])  # 每个子进程单独运行 Qt 的事件循环
    original_start = main.Controller.start  # 保留真正的启动方法，方便在测试里统计调用次数
    api = Mock(refresh_token='')  # 用模拟对象代替真正的服务接口
    payload = dict(account={'email': 'test@example.invalid'}, access_token='a', refresh_token='r')  # 使用虚构的登录结果测试窗口切换
    api.redeem_ticket.return_value = payload  # 模拟客户端成功换取登录凭据
    api.poll_ticket.return_value = {'ready': True, 'ticket': 'test-ticket'}  # 让网页轮询返回已完成授权的结果
    login_window.LoginWindow._startup_check = lambda self: None  # 不在启动测试中请求线上版本信息
    login_window.LoginWindow._api = lambda self: api  # 登录窗口只使用模拟的服务对象
    login_window.registry_store = Mock()  # 用模拟对象代替真正的registry_store
    login_window.registry_store.device_name.return_value = 'test'  # 使用测试设备名称
    login_window.registry_store.device_id.return_value = 'test'  # 使用测试设备编号
    keystore.load_keys = lambda: {}  # 不读取本机保存的模型密钥
    keystore.get_key = lambda name: ''  # 模拟尚未配置个人密钥的状态
    sessions.list_sessions = lambda: []  # 不加载用户真实的历史对话
    result = directory / ('started-' + str(os.getpid()))  # 每个进入启动流程的进程留下独立的记录文件

    def start(controller):  # 给实际启动流程加一个计数标记
        result.write_text('starting')  # 在临时目录里准备测试要读取的文件
        if mode == 'race':  # 多进程同时启动时记下谁真正进入了启动流程
            time.sleep(.35)  # 给后台操作和窗口事件留出处理时间
        original_start(controller)  # 用原来的控制器执行正常启动流程
        login = controller.login  # 取出启动时创建的登录窗口
        login.version_verified = True  # 把version_verified标记为开启
        if mode == 'race':  # 并发用例只检查实例锁，无需走完整登录流程
            QTimer.singleShot(1700, app.quit)  # 等当前事件处理完再执行下一步
            return  # 并发用例只检查启动次数，不继续执行登录流程
        if mode == 'browser':  # 这条路径模拟网页登录成功后的回调
            with patch.object(login_window.QDesktopServices, 'openUrl', return_value=True):  # 记录要打开的链接，不启动浏览器
                login.start_login()  # 按正常流程开始浏览器登录
        else:  # 另一路直接模拟静默登录成功
            login._on_silent_login(payload)  # 模拟已保存的登录凭据直接通过检查

        def check():  # 检查登录完成后的窗口是否符合预期
            if controller.main is None or not sip.isdeleted(login):  # 主窗口可能还没创建完成，先检查当前状态
                QTimer.singleShot(20, check)  # 等当前事件处理完再执行下一步
                return  # 等窗口切换完成再检查旧窗口
            assert controller.login is None and controller.main.isVisible()  # 登录成功后控制器不能再引用旧登录窗
            assert not any(isinstance(w, main.LoginWindow) for w in app.topLevelWidgets())  # 确认旧窗口没有残留在仍可见的窗口列表中
            controller.logout()  # 模拟用户从主窗口退出登录
            again = controller.login  # 取到退出后重新创建的登录窗口
            assert again.isVisible() and controller.main is None  # 检查新窗口已经显示且没有继续使用旧窗口
            again.version_verified = True  # 把version_verified标记为开启
            again._on_silent_login(payload)  # 再走一遍自动登录，确认第二次也能正常进入
            QTimer.singleShot(50, finish)  # 等当前事件处理完再执行下一步

        def finish():  # 退出测试窗口，结束本次事件循环
            assert controller.login is None and controller.main.isVisible()  # 重新登录后也要释放登录窗口
            assert sum(w.isVisible() for w in app.topLevelWidgets()) == 1  # 此时桌面上只应该有一个可见的主窗口
            result.write_text('passed')  # 在临时目录里准备测试要读取的文件
            controller.main.close()  # 关闭主窗口

        QTimer.singleShot(50, check)  # 等当前事件处理完再执行下一步
        QTimer.singleShot(5000, lambda: app.exit(2))  # 等当前事件处理完再执行下一步

    main.Controller.start = start  # 替换测试进程内的启动方法，记录实际调用次数
    if mode == 'race':  # 并发测试要让每个进程经过同一把锁
        (directory / ('ready-' + str(os.getpid()))).touch()  # 报告这个子进程已经准备好同时启动
        deadline = time.monotonic() + 15  # 设置等待其他测试进程的最晚时间
        while not (directory / 'go').exists() and time.monotonic() < deadline:  # 等父进程统一通知，尽量同时尝试拿锁
            time.sleep(.01)  # 给后台操作和窗口事件留出处理时间
    sys.exit(main._run_instance(app))  # 使用实际的单实例入口启动并返回退出码


class StartupTests(unittest.TestCase):  # 验证多个进程和两种登录方式下的窗口状态
    def run_group(self, mode, count):  # 给同一组模拟进程安排共用的运行目录
        with tempfile.TemporaryDirectory() as temp:  # 在独立的临时目录里准备测试数据
            directory = Path(temp)  # 把目录转成可以拼接和检查的本地路径
            processes = [subprocess.Popen([sys.executable, '-B', __file__, temp, mode],  # 启动一组子进程，分别模拟用户再次打开程序
                                          cwd=ROOT, stdout=subprocess.DEVNULL)  # 从项目根目录运行并收集输出，方便出错时定位
                         for _ in range(count)]  # 按给定数量创建一组客户端进程
            try:  # 收集子进程结果，异常时也要收尾
                if mode == 'race':  # 多进程场景要给先拿到锁的进程足够时间
                    deadline = time.monotonic() + 12  # 限制等待所有进程就绪的时间
                    while len(list(directory.glob('ready-*'))) < count and time.monotonic() < deadline:  # 检查每个子进程是否都已经写好就绪标记
                        time.sleep(.02)  # 给后台操作和窗口事件留出处理时间
                    self.assertEqual(len(list(directory.glob('ready-*'))), count)  # 等所有子进程都准备好再同时启动
                    (directory / 'go').touch()  # 用一个共用文件同时放行所有进程
                for child in processes:  # 逐个等测试进程退出并检查返回结果
                    self.assertEqual(child.wait(timeout=20), 0)  # 每个子进程都应正常退出
                starts = list(directory.glob('started-*'))  # 单独复制一份启动次数，方便后面修改
                self.assertEqual(len(starts), 1)  # 只有一个进程真正启动客户端
                if mode != 'race':  # 登录场景还要检查注销和重新登录
                    self.assertEqual(starts[0].read_text(), 'passed')  # 启动成功的进程要写下检查结果
                self.assertFalse((directory / 'YvxinAgent' / 'desktop.lock').exists())  # 最后退出时不能留下桌面锁文件
            finally:  # 无论这轮操作是否成功都要收尾
                for child in processes:  # 退出测试前挨个检查子进程
                    if child.poll() is None:  # 只清理还没退出的测试进程
                        child.kill()  # 测试超时后只终止这次创建且还没退出的子进程
                        child.wait()  # 等进程真正退出再清理临时目录

    def test_concurrent_start(self):  # 同时打开多个客户端时只有一个进入启动流程
        self.run_group('race', 6)  # 同时启动多个实例检查互斥效果

    def test_browser_login_closes_window_and_relogin(self):  # 浏览器授权后检查登录窗销毁和再次登录
        self.run_group('browser', 1)  # 执行网页登录、退出和重新登录场景

    def test_silent_login_closes_window_and_relogin(self):  # 静默登录也要关闭旧登录窗，并支持重新登录
        self.run_group('silent', 1)  # 执行自动登录、退出和重新登录场景


if __name__ == '__main__':  # 直接运行这个脚本时先区分测试入口和子进程入口
    if len(sys.argv) == 3 and sys.argv[2] in ('race', 'silent', 'browser'):  # 子进程从参数里取得这次测试的路径和模式
        run_child(Path(sys.argv[1]), sys.argv[2])  # 子进程按父进程传入的模式执行测试
    unittest.main()  # 单独运行文件时执行这里的测试
