"""验证提示框切换时的清理，以及登录后的窗口激活策略。"""  # 验证登录、更新和窗口切换的时序
import os  # 访问系统环境和路径
import hashlib  # 计算文件或数据的摘要
import requests  # 向测试服务发送 HTTP 请求
import sys  # 访问 Python 的运行参数和模块路径
import unittest  # 使用标准库的测试用例和断言
import tempfile  # 把测试文件放在临时目录
import threading  # 协调工作线程和测试线程
import time  # 记录时间或等待异步操作
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import Mock, patch  # 模拟外部依赖并记录调用

os.environ['QT_QPA_PLATFORM'] = 'offscreen'  # 在后台运行 Qt 界面测试
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'client'))  # 让 Python 找到仓库里的客户端
from PyQt5.QtWidgets import QApplication, QWidget, QPushButton  # 创建窗口并定位其中的按钮
with tempfile.TemporaryDirectory() as test_data:  # 准备一次性的客户端数据目录
    with patch('app.paths.data_dir', return_value=Path(test_data)):  # 避免读取用户本地资料
        from app.ui.main_window import MainWindow, Overlay  # 加载主窗口和弹层组件
from app.ui import activation  # 调用窗口激活逻辑
from app.ui import login_window  # 加载登录窗口模块
from PyQt5.QtCore import Qt  # 使用 Qt 的按键和窗口常量
from PyQt5.QtTest import QTest  # 模拟用户操作并等待界面响应


class BrowserLoginTests(unittest.TestCase):  # 模拟浏览器登录与客户端更新并行时的情况
    @classmethod  # 让测试类统一管理共用资源
    def setUpClass(cls):  # 同一组测试只初始化一次
        cls.app = QApplication.instance() or QApplication([])  # 复用已有的 Qt 应用，避免重复创建
        cls.app.setQuitOnLastWindowClosed(False)  # 关闭最后一个窗口后仍保留测试进程

    def setUp(self):  # 每个用例开始前重新准备环境
        self.api = Mock()  # 准备可控制返回值的接口对象
        with patch.object(login_window.LoginWindow, '_startup_check'):  # 创建窗口时先跳过自动检查
            self.window = login_window.LoginWindow({})  # 使用空配置构造登录窗口
        self.window.version_verified = True  # 默认当作已通过版本检查
        self.addCleanup(self.window.close)  # 测试结束时关闭窗口
        self.window._api = Mock(return_value=self.api)  # 让窗口使用模拟接口
        self.open_url = self.enterContext(patch.object(login_window.QDesktopServices, 'openUrl', return_value=True))  # 拦截打开浏览器的动作，默认打开成功
        store = self.enterContext(patch.object(login_window, 'registry_store'))  # 隔离 Windows 注册表读写
        store.device_id.return_value = 'device'  # 让设备标识在测试中保持不变
        store.device_name.return_value = 'desktop'  # 指定票据兑换用的设备名
        self.save = store.save_tokens  # 保留写入令牌的调用记录
        self.payload = {'access_token': 'a', 'refresh_token': 'r', 'account': {'email': 'user@example.com'}}  # 准备成功登录后应收到的账号和两种令牌
        self.api.redeem_ticket.return_value = self.payload  # 让兑换接口返回这份结果
        self.success = Mock()  # 记录窗口是否通知登录成功
        self.window.login_success.connect(self.success)  # 监听登录成功信号

    def until(self, predicate):  # 等待异步条件成立，期间保持界面响应
        deadline = time.monotonic() + 4  # 最多等待四秒
        while not predicate() and time.monotonic() < deadline:  # 条件还没满足且尚未超时就继续
            QTest.qWait(10)  # 给 Qt 十毫秒处理排队事件
        self.assertTrue(predicate())  # 到时仍未达成就让测试失败

    def test_silent_login_cannot_beat_version_check(self):  # 检查自动登录不能绕过版本检查
        waiting = threading.Event()  # 用事件暂时拦住版本响应
        self.addCleanup(waiting.set)  # 即使测试中断也要放行工作线程
        self.api.get_version.side_effect = lambda current: (  # 让版本接口晚于自动登录返回
            waiting.wait(4) and {'version': '0.10.0', 'force': False, 'download_url': '/download/setup.exe'})  # 收到放行信号后告知有新版可用
        self.api.me.return_value = {'account': {}, 'license': {}}  # 模拟自动恢复账号成功
        self.api.models.return_value = {}  # 不需要真实模型列表
        self.window._startup_check()  # 同时启动版本检查和登录恢复
        self.until(lambda: self.window.worker_me is None)  # 先等账号查询结束
        self.window.start_login()  # 在版本结果回来前尝试手动登录
        self.open_url.assert_not_called()  # 不应打开浏览器
        self.success.assert_not_called()  # 也不能提前进入主窗口
        waiting.set()  # 现在才允许版本检查返回
        self.until(lambda: not self.window.update_box.isHidden())  # 等待更新提示出现
        self.success.assert_not_called()  # 检测到新版后仍不能放行
        self.assertFalse(self.window.version_verified)  # 确认版本尚未通过验证
        self.assertEqual(self.window.update_btn.text(), '立即更新')  # 按钮应提示用户立即更新
        self.open_url.assert_not_called()  # 检查期间始终没有拉起浏览器

    def test_version_check_failure_and_retry_after_silent_login(self):  # 检查自动登录完成后版本检查失败能否重试
        from app.api import ApiError  # 使用客户端实际识别的错误类型
        self.api.get_version.side_effect = [ApiError('network', 'offline'),  # 第一次检查模拟断网
                                            {'version': login_window.APP_VERSION, 'force': False}]  # 第二次报告版本一致，无需强制更新
        self.api.me.return_value = {'account': {}, 'license': {}}  # 账号恢复照常成功
        self.api.models.return_value = {}  # 不依赖真实模型数据
        self.window._startup_check()  # 开始检查版本和恢复账号
        self.until(lambda: self.window.worker_me is None and self.window.worker_version is None)  # 等两个任务都结束
        self.success.assert_not_called()  # 版本失败时不应报告登录成功
        self.assertFalse(self.window.login_btn.isEnabled())  # 手动登录按钮也应禁用
        self.window.update_btn.click()  # 点击重试版本检查
        self.until(lambda: self.success.called)  # 等待窗口放行已恢复的登录
        self.success.assert_called_once()  # 成功信号应只发一次
        self.api.me.assert_called_once()  # 重试不需要重新查询账号

    def test_verified_update_and_uac_cancel(self):  # 检查安装包通过校验后取消系统授权的行为
        with tempfile.TemporaryDirectory() as temp:  # 在临时目录下载测试安装包
            self.enterContext(patch('app.updater.data_dir', return_value=Path(temp)))  # 隔离客户端真正的数据目录
            self.window.version_verified = False  # 模拟还不能登录的更新阶段
            content = b'example installer'  # 用固定字节代替真实安装程序
            self.window._on_version({'version': '1.0.0', 'download_url': '/download/setup.exe',  # 提供新版版本号和下载地址
                                     'sha256': hashlib.sha256(content).hexdigest()})  # 使用与测试内容相符的文件摘要
            response = requests.Response()  # 构造一份模拟下载响应
            response.status_code = 200  # 模拟下载请求成功
            response.headers['Content-Length'] = str(len(content))  # 声明正确的文件长度
            response._content = content  # 填入模拟安装包内容
            response._content_consumed = True  # 告诉请求库数据已经读完
            self.enterContext(patch('app.updater.requests.get', return_value=response))  # 让下载器读到这份响应
            error = OSError('cancelled')  # 模拟用户拒绝系统授权
            error.winerror = 1223  # 标明 Windows 的用户取消错误码
            with patch.object(login_window, 'start_update', side_effect=error) as start:  # 安装器尝试启动时抛出取消异常
                self.window.update_btn.click()  # 开始下载更新
                self.window.update_btn.click()  # 立刻再点一次，检查能否防止重复启动
                self.until(lambda: self.window.download is None)  # 等待下载任务结束
                start.assert_called_once()  # 安装程序只应尝试启动一次
                self.assertEqual(Path(start.call_args.args[0]).read_bytes(), content)  # 核对交给安装器的文件和预期一致
                self.assertEqual(self.window.progress.value(), 100)  # 下载完成时进度应到百分之百
                self.assertIn('取消', self.window.status.text())  # 提示用户已取消操作
                self.assertTrue(self.window.update_btn.isEnabled())  # 允许再次发起更新
                self.assertFalse(self.window._closed)  # 登录窗口应继续保留
                self.success.assert_not_called()  # 取消安装不能当作登录成功

    def test_download_failure_never_launches_setup(self):  # 检查下载出错时绝不启动安装器
        for failure in ('corrupt', 'network'):  # 分别模拟文件损坏和断网
            with tempfile.TemporaryDirectory() as temp, patch('app.updater.data_dir', return_value=Path(temp)):  # 两种情况各自使用独立下载目录
                self.window.version_verified = False  # 把窗口置于待更新状态
                self.window._on_version({'version': '1.0.0', 'download_url': '/download/setup.exe',  # 向窗口提供可下载的新版本
                                         'sha256': 'f' * 64})  # 给出与损坏内容不匹配的摘要
                with patch('app.updater.requests.get') as get, patch.object(login_window, 'start_update') as start:  # 拦截网络下载和启动安装器两处操作
                    response = get.return_value.__enter__.return_value  # 取得下载器进入 with 后使用的响应
                    response.headers = {}  # 模拟服务端没有声明文件大小
                    response.iter_content.return_value = [b'damaged']  # 让下载流返回损坏的数据
                    if failure == 'network':  # 轮到网络故障这一组时
                        response.iter_content.side_effect = requests.ConnectionError()  # 在读取文件内容时模拟断网
                    self.window.update_btn.click()  # 点击按钮开始更新
                    self.until(lambda: self.window.download is None)  # 等待后台下载流程退出
                    start.assert_not_called()  # 不能把坏文件交给安装器
                    self.assertEqual(list(Path(temp).rglob('*.exe')), [])  # 下载目录不能留下可执行文件
                    self.assertTrue(self.window.login_btn.isHidden())  # 此时仍不应露出登录入口
                    self.window.start_login()  # 直接调用登录方法再试
                    self.open_url.assert_not_called()  # 也不能绕过更新打开网页
                    self.assertTrue(self.window.update_btn.isEnabled())  # 用户应可以重新下载

    def test_restore_failure_after_forced_update_keeps_login_disabled(self):  # 检查强制更新后自动登录失败也不能开放登录
        release = threading.Event()  # 先暂停账号恢复请求
        self.addCleanup(release.set)  # 退出时保证等待中的线程得到释放
        from app.api import ApiError  # 加载接口异常类型

        def expire():  # 模拟延迟到达的凭据过期响应
            release.wait(4)  # 让版本检查先完成
            raise ApiError('expired', 'expired')  # 再报告原登录凭据过期

        self.api.me.side_effect = expire  # 让账号查询走刚定义的延迟失败流程
        self.api.get_version.return_value = {'version': '1.0.0', 'force': True}  # 版本接口要求必须升级
        self.window._startup_check()  # 同时启动两项检查
        self.until(lambda: self.window.worker_version is None)  # 等待强制更新结果到达
        release.set()  # 允许账号请求返回错误
        self.until(lambda: self.window.worker_me is None)  # 等自动登录失败处理完毕
        self.assertFalse(self.window.login_btn.isEnabled())  # 登录按钮应继续禁用
        self.window.start_login()  # 直接尝试调用登录方法
        self.open_url.assert_not_called()  # 不应拉起浏览器

    def test_switching_back_waits_until_webpage_closes_then_retry_succeeds(self):  # 检查切回客户端后要等网页关闭才能重试
        first_started = threading.Event()  # 记录首次轮询是否已开始
        release_first = threading.Event()  # 控制首次轮询的返回时机
        self.addCleanup(release_first.set)  # 即使用例失败也不让线程一直等待

        def poll(challenge):  # 模拟前后两次网页登录的不同结果
            if not first_started.is_set():  # 识别第一次轮询
                first_started.set()  # 通知测试已经开始等待登录
                release_first.wait(4)  # 暂缓返回网页状态
                return {'ready': False, 'page_state': 'closed'}  # 模拟用户关掉网页且尚未登录
            return {'ready': True, 'ticket': 'current'}  # 重试时返回本轮新票据

        self.api.poll_ticket.side_effect = poll  # 将模拟轮询接到登录流程
        self.window.login_btn.click()  # 初次点击打开浏览器
        self.until(first_started.is_set)  # 等客户端开始轮询
        self.app.applicationStateChanged.emit(Qt.ApplicationActive)  # 模拟用户切回客户端窗口
        self.assertFalse(self.window.login_btn.isEnabled())  # 此时还不允许重试
        self.assertEqual(self.window.login_btn.text(), '等待登录…')  # 按钮文字应表明正在等待
        self.window.login_btn.click()  # 尝试重复点击
        self.open_url.assert_called_once()  # 浏览器仍然只打开过一次
        release_first.set()  # 通知客户端网页已经关闭
        self.until(self.window.login_btn.isEnabled)  # 等登录按钮恢复可用
        self.assertEqual(self.window.login_btn.text(), '打开浏览器登录')  # 按钮文案应恢复为打开浏览器
        self.assertTrue(self.window.login_btn.isEnabled())  # 确认此时可以重试
        self.assertTrue(self.window.progress.isHidden())  # 等待进度条应隐藏
        self.assertEqual(self.window.status.text(), '')  # 清空上次等待的状态文字
        self.success.assert_not_called()  # 仅关闭页面不算完成登录
        self.window.login_btn.click()  # 再次打开网页登录
        self.until(lambda: self.success.called)  # 等待第二次登录成功
        old, new = [call.args[0] for call in self.api.poll_ticket.call_args_list]  # 取出两次登录使用的随机串
        self.assertNotEqual(old, new)  # 重试必须生成新的随机串
        self.api.redeem_ticket.assert_called_once_with('current', new, 'desktop')  # 仅用新随机串兑换当前票据
        self.save.assert_called_once_with('a', 'r', 'user@example.com')  # 只保存一次正确的账号和令牌

    def test_grant_arriving_after_focus_is_accepted_once(self):  # 检查切回窗口后才到达的授权只处理一次
        redeem_started = threading.Event()  # 记录是否开始兑换票据
        release = threading.Event()  # 控制兑换响应何时返回
        self.addCleanup(release.set)  # 结束测试时解除等待
        self.api.poll_ticket.return_value = {'ready': True, 'ticket': 'ok', 'page_state': 'closed'}  # 模拟网页已关闭，但服务器已有票据

        def redeem(*args):  # 模拟还在处理中的票据兑换
            redeem_started.set()  # 通知测试兑换已经开始
            release.wait(4)  # 先不返回结果，留出重复点击的时间
            return self.payload  # 恢复后返回有效凭据

        self.api.redeem_ticket.side_effect = redeem  # 安装延迟兑换的模拟接口
        self.window.login_btn.click()  # 发起浏览器登录
        self.app.applicationStateChanged.emit(Qt.ApplicationActive)  # 模拟焦点回到客户端
        self.until(lambda: redeem_started.is_set() and not self.window.login_btn.isEnabled())  # 等兑换开始，按钮应处于禁用状态
        self.window.login_btn.click()  # 用户再次尝试点击
        self.open_url.assert_called_once()  # 不能再开一个登录页面
        release.set()  # 现在才让兑换成功
        self.until(lambda: self.success.called)  # 等窗口发出成功信号
        self.success.assert_called_once_with(self.payload, self.api)  # 成功结果和对应接口对象只能提交一次

    def test_browser_open_error_leaves_entry_available(self):  # 检查浏览器没打开时能否重试
        self.open_url.return_value = False  # 模拟系统未能打开链接
        self.window.login_btn.click()  # 点击网页登录入口
        self.assertIn('无法打开', self.window.status.text())  # 窗口应解释为什么没有打开网页
        self.assertTrue(self.window.login_btn.isEnabled())  # 登录入口仍可以点击
        self.assertIsNone(self.window.poll_worker)  # 不应该创建轮询线程
        self.api.poll_ticket.assert_not_called()  # 也不应发出任何查询请求

    def test_closing_client_during_redemption_drops_late_success(self):  # 检查关掉窗口后如何处理迟到的兑换结果
        entered = threading.Event()  # 记录工作线程进入兑换步骤的时刻
        release = threading.Event()  # 控制兑换完成的时机
        self.addCleanup(release.set)  # 保证测试结束时能释放等待
        self.api.poll_ticket.return_value = {'ready': True, 'ticket': 'ticket'}  # 让轮询立即返回票据

        def redeem(*args):  # 模拟一笔尚未完成的兑换
            entered.set()  # 通知主线程可以关闭窗口
            release.wait(4)  # 在关窗前先不返回结果
            return self.payload  # 关窗后才交付登录凭据

        self.api.redeem_ticket.side_effect = redeem  # 用延迟响应替换正常兑换
        self.window.login_btn.click()  # 点击登录入口
        self.until(entered.is_set)  # 确认兑换已经在进行
        # 单独监听工作线程的完成信号，确保断言发生在迟到的响应送达之后。
        delivered = Mock()  # 记录工作线程何时交付结果
        signals = self.window.poll_worker.signals  # 拿到当前线程的信号对象
        signals.success.connect(delivered, type=Qt.QueuedConnection)  # 通过界面事件队列接收完成信号
        self.window.close()  # 先关闭登录窗口
        release.set()  # 再放行工作线程
        self.until(lambda: delivered.called)  # 确认迟到的结果确实送到了
        self.save.assert_not_called()  # 关闭后不能把令牌写进注册表
        self.success.assert_not_called()  # 也不能再触发登录成功


class DesktopFlowTests(unittest.TestCase):  # 检查弹层、会话结束和窗口激活
    @classmethod  # 让测试类统一管理共用资源
    def setUpClass(cls):  # 同一组测试只初始化一次
        cls.app = QApplication.instance() or QApplication([])  # 复用已有的 Qt 应用，避免重复创建
        cls.app.setQuitOnLastWindowClosed(False)  # 关闭最后一个窗口后仍保留测试进程

    def test_message_buttons_removed_before_form_shown(self):  # 检查弹窗切换到表单前已经移除原来的按钮
        parent = QWidget()  # 建立承载弹层的父窗口
        parent.resize(1200, 900)  # 提供足够的布局空间
        overlay = Overlay(parent)  # 把弹层放进父窗口
        overlay.open_message('提示', '测试消息')  # 先显示带按钮的普通提示
        old = overlay.card.findChildren(QPushButton)[0]  # 保存旧按钮引用，方便切换后检查
        from app.ui.workspace import NameForm  # 复用项目目录和会话菜单组件
        panel = NameForm("dark", "rename", "示例")  # 准备填写名称和选择位置的表单
        overlay.open_form(panel)  # 用同一个弹层从提示框切换到名称表单
        # 不等待 DeferredDelete，也必须立刻看不到、点不到旧按钮。
        self.assertTrue(old.isHidden())  # 原按钮应立即隐藏
        self.assertIsNone(old.parent())  # 它也不再挂在原父控件下
        self.assertNotIn(old, overlay.card.findChildren(QPushButton))  # 旧按钮应从浮层的按钮列表里移除
        self.assertEqual(overlay.card_layout.count(), 1)  # 布局中只应剩下新面板
        overlay.close_overlay()  # 关闭设置弹层
        self.assertEqual(overlay.card_layout.count(), 0)  # 关闭后布局应完全清空
        parent.deleteLater()  # 交给 Qt 稍后释放父窗口

    def test_repeated_messages_do_not_accumulate_buttons(self):  # 检查反复弹出消息是否会积累多余按钮
        parent = QWidget()  # 创建测试用父窗口
        parent.resize(1200, 900)  # 设定固定窗口尺寸
        overlay = Overlay(parent)  # 创建可重复使用的弹层
        for _ in range(5):  # 连续打开和关闭五轮
            overlay.open_message('提示', '消息')  # 显示普通消息
            self.assertEqual(len(overlay.card.findChildren(QPushButton)), 1)  # 每轮都只能看到一个按钮
        overlay.close_overlay()  # 关闭本轮提示
        self.assertEqual(overlay.card.findChildren(QPushButton), [])  # 关闭后不应留下按钮
        parent.deleteLater()  # 延迟释放测试窗口

    def test_ban_stops_active_work_and_clears_local_session(self):  # 检查封禁时能否停止工作并清掉本地会话
        window = Mock()  # 模拟正在工作的主窗口
        window._session_error = ""  # 开始时没有会话错误
        with patch("app.ui.main_window.registry_store.clear_tokens") as clear:  # 拦截注册表清理，保留真实登录凭据
            MainWindow._end_session(window, "账号已封禁")  # 模拟客户端收到封禁通知
            clear.assert_called_once()  # 本地令牌应清理一次
        window.worker.stop.assert_called_once()  # 请求停止当前工作线程
        window.centralWidget.return_value.setEnabled.assert_called_once_with(False)  # 停止期间不能再操作主界面
        self.assertEqual(window.api.access_token, "")  # 清空当前访问令牌
        self.assertEqual(window.api.refresh_token, "")  # 同时清空刷新令牌
        # 等工作线程安全结束后返回登录页，不能再次执行任务。
        MainWindow._on_finished(window)  # 模拟工作线程已经安全退出
        window.session_ended.emit.assert_called_once_with("账号已封禁")  # 此时才带着封禁原因发出会话结束信号

    def test_heartbeat_ignores_network_failure_and_rotated_token(self):  # 检查心跳不会误用旧令牌对应的检查结果
        window = Mock()  # 准备一个已登录的主窗口
        window._account_busy.return_value = False  # 模拟账号操作已经结束
        window.api.refresh_token = "current"  # 标明客户端当前使用的令牌
        MainWindow._handle_session_check(window, "current", "")  # 模拟没有明确错误信息的检查结果
        MainWindow._handle_session_check(window, "previous", "登录状态已失效")  # 再让上一份令牌的失效提示迟到
        window._end_session.assert_not_called()  # 两种情况都不应强制退出
        MainWindow._handle_session_check(window, "current", "账号已封禁")  # 这次收到当前令牌对应的封禁结果
        window._end_session.assert_called_once_with("账号已封禁")  # 只有这一次才应结束会话

    def test_activation_preserves_non_minimized_state(self):  # 检查激活时不改变非最小化窗口的状态
        window = Mock()  # 用模拟窗口记录操作
        window.isMinimized.return_value = False  # 窗口当前没有最小化
        window.winId.return_value = 123  # 给它一个固定的系统句柄
        with patch.object(activation, '_raise_native', return_value=True) as native:  # 模拟 Windows 成功激活窗口
            activation.activate_window(window)  # 调用客户端的激活函数
        window.showNormal.assert_not_called()  # 不应把最大化等状态重置掉
        window.activateWindow.assert_called_once()  # Qt 的激活方法应调用一次
        native.assert_called_once_with(123)  # 系统调用也应拿到正确句柄

    def test_activation_restores_minimized_window(self):  # 检查激活前是否还原最小化的窗口
        window = Mock()  # 构造测试窗口
        window.isMinimized.return_value = True  # 模拟窗口已最小化
        window.winId.return_value = 123  # 给出模拟系统句柄
        with patch.object(activation, '_raise_native', return_value=True):  # 避免真正操作桌面上的窗口
            activation.activate_window(window)  # 执行激活流程
        window.showNormal.assert_called_once()  # 窗口应恢复显示一次

    def test_native_activation_always_removes_topmost(self):  # 检查系统调用出错后能否撤销临时置顶
        native = Mock()  # 用模拟对象替代 Windows 接口
        native.SetWindowPos.side_effect = [OSError('test failure'), True]  # 第一次设置窗口位置失败，清理时成功
        with patch.object(activation.ctypes, 'WinDLL', return_value=native):  # 让系统库加载返回模拟对象
            with self.assertRaises(OSError):  # 原始异常应继续向外抛出
                activation._raise_native(123)  # 尝试将指定窗口拉到前台
        self.assertEqual([c.args[1] for c in native.SetWindowPos.call_args_list], [-1, -2])  # 即使置顶报错也应尝试取消置顶


if __name__ == '__main__':  # 仅在直接运行脚本时执行
    unittest.main()  # 发现并运行本文件的测试
