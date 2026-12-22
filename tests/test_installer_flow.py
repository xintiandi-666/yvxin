"""安装器行为回归：替换外部启动和系统修改操作，验证成功页按钮、失败重试及安装中关闭限制。"""  # 模拟安装和升级过程中用户能做的操作

import os,sys,tempfile,unittest  # 准备环境、临时目录和单元测试
import subprocess  # 用独立进程模拟另一次启动
import uuid  # 给这轮测试生成不会冲突的标识
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import patch  # 临时替换被测代码的依赖
from contextlib import ExitStack, nullcontext  # 在用例退出时按顺序恢复临时设置
os.environ['QT_QPA_PLATFORM']='offscreen'  # 测试期间不在桌面显示安装器
ROOT=Path(__file__).resolve().parents[1]  # 定位项目根目录
sys.path.insert(0,str(ROOT/'installer'))  # 优先加载当前项目的安装器
from PyQt5.QtWidgets import QApplication,QMessageBox  # 创建界面并接管消息框
import installer_app as ui  # 加载安装器界面
import common  # 使用安装和卸载共用的操作
from setup_instance import setup_instance  # 多个安装入口共用一把系统锁


class InstanceTests(unittest.TestCase):  # 用独立进程验证安装器只能启动一个实例
    def test_distinct_processes_share_one_lock_and_release_on_exit(self):  # 两个进程要能看到同一把锁，退出时应自动释放
        name = "Local\\YvxinAgent-test-" + uuid.uuid4().hex  # 给本轮测试分配独立的锁名，不影响正常安装
        code = ("from setup_instance import setup_instance\n"  # 准备一个只负责尝试拿锁的短脚本
                f"with setup_instance({name!r}) as primary: print(int(primary))")  # 子进程和父进程使用同一个互斥对象名
        def another_process():  # 启动另一个测试进程尝试获取同一把锁
            return subprocess.check_output([sys.executable, "-B", "-c", code],  # 用另一个 Python 进程检查能否拿到锁
                                           cwd=ROOT/"installer", text=True, timeout=15).strip()  # 从安装器目录启动并限制等待时间
        with setup_instance(name) as first:  # 父进程先取得锁，模拟安装器正在运行
            self.assertTrue(first)  # 第一个安装进程应拿到锁
            self.assertEqual(another_process(), "0")  # 安装器还开着时，第二个进程拿不到锁
        self.assertEqual(another_process(), "1")  # 退出后其他进程就能取得这把锁

    def test_second_setup_activates_first_without_opening_ui(self):  # 再次启动安装器时只唤回已有窗口
        for args in ([], ["--update", "D:/custom", "0.3.29"], ["--silent", "D:/custom"]):  # 分别模拟手动安装、更新和静默安装
            # 用指定参数模拟从命令行启动
            # 模拟安装器是否已被其他进程占用
            with self.subTest(args=args), patch.object(sys, "argv", ["setup"]+args), \
                    patch.object(ui, "setup_instance", return_value=nullcontext(False)), \
                    patch.object(ui, "run_setup") as run, patch.object(ui, "activate_setup") as activate:  # 拦下安装向导，记录它是否启动
                result = ui.main()  # 执行安装入口，保留它的退出码
                run.assert_not_called()  # 第二个进程不能再打开安装向导
                if "--silent" in args:  # 静默调用不应该把窗口弹到用户面前
                    activate.assert_not_called()  # 静默安装不应把窗口切到前台
                    self.assertNotEqual(result, 0)  # 静默安装遇到占用时以失败退出
                else:  # 其余情况走下面的处理
                    activate.assert_called_once()  # 普通启动只需唤起已有的安装窗口
                    self.assertEqual(result, 0)  # 成功唤起窗口就可以正常退出


class InstallationLookupTests(unittest.TestCase):  # 核对安装位置的查找和判断规则
    def test_registry_custom_location_and_stale_records(self):  # 测试自定义安装路径以及失效的注册表记录
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "我的应用 1"  # 在独立的临时目录里准备测试数据
        folder.mkdir()  # 在临时目录里建好测试文件夹
        for item in common.PROGRAM_FILES:  # 按程序要求准备一套完整的模拟文件
            (folder/item).write_text("0.3.28")  # 每个文件只需要有可检查的内容
        reg = common.winreg  # 取出安装器实际使用的注册表接口
        values = {}  # 先留出位置存放values
        def open_key(hive, key, *args):  # 用测试数据模拟打开注册表项
            return nullcontext((hive,key))  # 返回一个能像注册表句柄一样配合 with 使用的对象
        def query(key, name):  # 模拟读取指定的注册表字段
            if name not in values.get(key, {}):  # 查询不到这个字段时模拟系统报错
                raise FileNotFoundError  # 停止这次操作并说明失败的原因
            return values[key][name], reg.REG_SZ  # 找到时同时返回内容和注册表类型
        # 模拟打开安装信息所在的注册表项
        # 从测试数据中读取注册表字段
        # 模拟创建注册表项，避免改动本机设置
        # 记录要写回注册表的值
        # 让安装器使用测试指定的默认路径
        with patch.object(reg,"OpenKey",side_effect=open_key), \
                patch.object(reg,"QueryValueEx",side_effect=query), \
                patch.object(reg,"CreateKeyEx",side_effect=open_key), \
                patch.object(reg,"SetValueEx",side_effect=lambda k,n,_,t,v: values.setdefault(k,{}).update({n:v})), \
                patch.object(common,"default_install_dir",return_value=folder/"empty"), \
                patch.dict(os.environ,{"ProgramFiles":str(folder/"empty")}):  # 用临时设置代替真实环境
            common.write_uninstall_entry(folder,"0.3.27")  # 把模拟安装路径写入测试注册表
            self.assertEqual(common.installed_info()["version"],"0.3.28")  # 核对从本机读到的安装版本
            values[(reg.HKEY_CURRENT_USER,common.UNINSTALL_KEY)]["InstallLocation"]=str(folder/"gone")  # 故意留下一条失效的用户级记录
            self.assertEqual(common.installed_info()["location"],folder)  # 安装路径要以用户选过的目录为准
            (folder/"Uninstall.exe").unlink()  # 移除测试卸载器，模拟安装不完整
            self.assertFalse(common.installed_info()["complete"])  # 缺少必要文件时标为安装不完整
            (folder/common.EXE_NAME).unlink()  # 再让主程序缺失，检查过期记录会被略过
            self.assertIsNone(common.installed_info())  # 路径已失效时忽略这条安装记录

    def test_install_payload_cannot_downgrade_existing_directory(self):  # 旧安装包不能把已有程序降级
        with tempfile.TemporaryDirectory() as tmp:  # 在独立的临时目录里准备测试数据
            root=Path(tmp)  # 后续文件全部放在临时目录里
            for folder, version in [(root/"old","0.3.9"),(root/"new","0.3.29")]:  # 分别准备新版目标目录和较旧的安装包
                folder.mkdir()  # 在临时目录里建好测试文件夹
                for name in common.PROGRAM_FILES:  # 给两份安装都准备必要的程序文件
                    (folder/name).write_text(version)  # 让文件内容能区分覆盖前后的版本
            with self.assertRaisesRegex(ValueError,"更高版本"):  # 这里预期抛出异常，防止错误输入被当成成功处理
                common.install_payload(root/"old",root/"new")  # 尝试使用旧包覆盖新程序，预期会被拒绝
            self.assertEqual((root/"new"/"version.txt").read_text(),"0.3.29")  # 拒绝降级后应保留目录里的较新版本

class InstallerFlowTests(unittest.TestCase):  # 检查安装器在成功、失败和升级时的表现
    @classmethod  # 让测试类统一管理共用资源
    def setUpClass(cls):  # 同一组测试只初始化一次
        cls.app=QApplication.instance() or QApplication([])  # 复用已有的 Qt 应用，避免重复创建
        cls.app.setQuitOnLastWindowClosed(False)  # 关闭最后一个窗口后仍保留测试进程

    def setUp(self):  # 每个用例开始前重新准备环境
        self.temp=tempfile.TemporaryDirectory(dir=ROOT)  # 在项目内准备一次性测试目录
        self.folder=Path(self.temp.name)/'installed'  # 指定模拟安装路径
        self.folder.mkdir()  # 创建目标目录
        with patch.object(common,'installed_info',return_value=None):  # 模拟这台机器没有旧版本
            self.win=ui.InstallerWindow()  # 打开实际安装器窗口
        self.win._target=self.folder  # 把安装目标改到临时位置
        self.win.success_path.setText(str(self.folder))  # 让成功页显示同一条路径
        self.win.stack.setCurrentIndex(1)  # 默认先切换到成功页
        self.win.show()  # 显示窗口，方便检查点击后的状态
        self.app.processEvents()  # 处理排队的界面事件

    def tearDown(self):  # 每个用例结束后清理现场
        self.win._installing=False  # 清除安装中的标志，允许关闭
        self.win.close()  # 关掉测试窗口
        self.temp.cleanup()  # 清理本轮产生的临时文件

    def check_installed(self, current, latest, complete=True):  # 模拟查询本机已安装版本并打开对应界面
        info = dict(location=self.folder, exe=self.folder/common.EXE_NAME,  # 模拟安装在测试目录里的客户端
                    version=current, complete=complete)  # 同时指定本机版本和文件是否齐全
        # 模拟本机已有的安装记录
        # 指定本次测试使用的版本号
        # 用预设结果代替线上版本查询
        with patch.object(common,"installed_info",return_value=info), \
                patch.object(ui,"VERSION","0.3.29"), \
                patch.object(ui,"latest_version",return_value=latest) as fetch, \
                patch.object(ui.QThreadPool,"globalInstance") as pool:  # 用测试线程池接手后台任务
            pool.return_value.start.side_effect=lambda task: task.run()  # 在线程启动时直接返回预设的查询结果
            self.win._check_installed()  # 触发安装窗口实际使用的版本检查
            fetch.assert_called_once_with(current)  # 用已安装的版本号查询更新
        self.assertEqual(self.win.stack.currentIndex(),2)  # 检测到安装记录就显示已有安装页
        self.assertEqual(Path(self.win.path_input.text()),self.folder)  # 路径框先填入原安装目录

    def test_current_shows_latest_and_uses_original_path_for_repair(self):  # 同版本应显示已是最新，修复仍用原目录
        self.check_installed("0.3.29.0","0.3.29")  # 模拟本机和官网版本相同
        self.assertIn("当前安装版本为最新版",self.win.installed_text.text())  # 线上版本相同时提示已是最新版
        self.assertEqual(self.win.action,"open")  # 这时主按钮直接打开客户端
        self.win.reinstall_btn.click()  # 模拟用户点击重新安装按钮
        self.assertEqual(self.win.stack.currentIndex(),0)  # 选择重新安装后回到路径页
        self.assertEqual(Path(self.win.path_input.text()),self.folder)  # 重装默认沿用原来的安装位置

    def test_bundled_update_uses_original_path(self):  # 用本地安装包升级要沿用已有安装位置
        self.check_installed("0.3.28","0.3.29")  # 模拟手头安装包可以直接升级旧版本
        # 指定本次测试使用的版本号
        with patch.object(ui,"VERSION","0.3.29"), patch.object(common,"client_running",return_value=False), \
                patch.object(ui,"UpgradeWindow") as update:  # 用模拟窗口检查升级时收到的参数
            self.win.installed_action.click()  # 模拟用户点击安装操作按钮
            update.assert_called_once_with(self.folder,"0.3.29")  # 在原目录里更新到安装包携带的版本
            update.return_value.show.assert_called_once()  # 只显示一个更新窗口

    def test_remote_newer_than_setup_delegates_to_existing_client(self):  # 线上版本更高时交由已装的客户端更新
        self.check_installed("0.3.29","0.3.30")  # 模拟官网已经有比当前安装包更新的版本
        with patch.object(common,"client_running",return_value=False), patch.object(common,"launch_client") as launch:  # 模拟客户端的运行状态
            self.win.installed_action.click()  # 模拟用户点击安装操作按钮
            launch.assert_called_once_with(self.folder/common.EXE_NAME)  # 官网有更新的版本时交给已安装的客户端处理

    def test_running_application_is_not_forcibly_closed(self):  # 发现程序正在运行时不能强行结束它
        self.check_installed("0.3.28","0.3.29")  # 检查客户端仍在运行时怎样处理升级
        # 模拟客户端的运行状态
        with patch.object(common,"client_running",return_value=True), patch.object(common,"stop_client") as stop, \
                patch.object(QMessageBox,"information") as info, patch.object(ui,"UpgradeWindow") as update:  # 拦下提示框，避免测试停下来等点击
            self.win.installed_action.click()  # 模拟用户点击安装操作按钮
            stop.assert_not_called()  # 不要强制关闭正在使用的客户端
            info.assert_called_once()  # 给用户显示一次说明
            update.assert_not_called()  # 客户端还在运行时暂缓更新

    def test_unverified_version_does_not_claim_latest(self):  # 版本查询不成功就不能声称已经是最新版
        self.check_installed("0.3.29","")  # 准备无法查到线上版本的情况
        self.assertIn("无法在线确认",self.win.installed_text.text())  # 联网失败时说明版本尚未确认
        self.assertNotIn("为最新版",self.win.installed_text.text())  # 不能把查询失败当成已是最新版
        self.assertFalse(self.win.retry_btn.isHidden())  # 用户可以点按钮重新检查
        self.check_installed("0.3.28","")  # 再对比本地安装包是否仍然可用
        self.assertEqual(self.win.action,"update")  # 查到新版后把主操作换成更新

    def test_version_failure_and_retry_on_compact_screen(self):  # 小窗口也要能显示失败原因并重新检查
        info = dict(location=self.folder, exe=self.folder/common.EXE_NAME,  # 用临时目录里的安装信息测试版本检查
                    version="0.3.29", complete=True)  # 给小窗口准备一条完整的旧版安装记录
        self.win.resize(600,440)  # 给主窗口调整窗口尺寸 600
        # 指定本次测试使用的版本号
        with patch.object(ui,"VERSION","0.3.29"), patch.object(common,"installed_info",return_value=info), \
                patch.object(ui,"latest_version",side_effect=[OSError("offline"),"0.3.29"]):  # 用预设结果代替线上版本查询
            for attempt in range(2):  # 第一次查询失败后再重试一次
                if attempt:  # 第二次从重试按钮进入
                    self.win.retry_btn.click()  # 模拟用户点击重试按钮
                else:  # 其余情况走下面的处理
                    self.win._check_installed()  # 首次打开时直接发起一次检查
                self.assertFalse(self.win.installed_action.isEnabled())  # 查询期间先禁用操作按钮
                self.assertTrue(ui.QThreadPool.globalInstance().waitForDone(5000))  # 等待后台检查结束，最多等五秒
                self.app.processEvents()  # 让 Qt 处理当前排队的信号和界面刷新
                self.app.processEvents()  # 让 Qt 处理当前排队的信号和界面刷新
                self.assertTrue(self.win.installed_action.isEnabled())  # 查询结束后恢复操作按钮
                self.assertEqual(self.win.stack.currentWidget().verticalScrollBar().maximum(),0)  # 小窗口也能完整显示当前页
                self.assertIn("为最新版" if attempt else "无法在线确认",self.win.installed_text.text())  # 首次失败和重试成功应显示不同提示

    def test_newer_install_and_incomplete_install(self):  # 检查本机版本较新和安装文件不完整的情况
        self.check_installed("0.4.0","0.3.29")  # 模拟电脑上已经安装更高版本
        self.assertTrue(self.win.reinstall_btn.isHidden())  # 本机版本更高时隐藏重装入口
        self.assertEqual(self.win.action,"open")  # 优先打开已安装的较新版本
        self.check_installed("0.3.29","0.3.29",complete=False)  # 模拟文件不完整，需要原地修复的情况
        self.assertEqual(self.win.action,"repair")  # 缺失程序文件时提供修复操作
        self.assertNotIn("为最新版",self.win.installed_text.text())  # 安装不完整时不要提示已是最新版

    def test_done_closes_without_launching(self):  # 检查点完成是否只关闭安装器
        with patch.object(common,'launch_client') as launch:  # 拦截启动客户端的操作
            self.win.done_btn.click()  # 模拟点击完成
            self.assertFalse(self.win.isVisible())  # 安装器应不再显示
            launch.assert_not_called()  # 不应顺带启动客户端

    def test_open_directory_closes(self):  # 检查成功打开目录后的窗口状态
        with patch.object(ui.QDesktopServices,'openUrl',return_value=True) as open_dir:  # 模拟系统成功打开文件夹
            self.win.open_dir_btn.click()  # 点击打开安装目录
            self.assertEqual(Path(open_dir.call_args.args[0].toLocalFile()),self.folder)  # 核对实际交给系统的是安装位置
            self.assertFalse(self.win.isVisible())  # 打开成功后安装器应关闭

    def test_open_app_closes(self):  # 检查从成功页启动客户端
        with patch.object(common,'launch_client') as launch:  # 只记录启动请求，不运行程序
            self.win.launch_btn.click()  # 点击启动应用
            launch.assert_called_once_with(self.folder/common.EXE_NAME)  # 确认启动的是安装目录下的主程序
            self.assertFalse(self.win.isVisible())  # 启动成功后应关闭安装器

    def test_failed_launch_keeps_window(self):  # 检查程序启动失败时能否留下重试入口
        with patch.object(common,'launch_client',side_effect=PermissionError('blocked')),patch.object(QMessageBox,'warning') as warn:  # 模拟没有启动权限并拦截提示框
            self.win.launch_btn.click()  # 尝试打开客户端
            self.assertTrue(self.win.isVisible())  # 安装器应继续显示
            warn.assert_called_once()  # 应弹出一次失败提示

    def test_failed_directory_keeps_window(self):  # 检查打开目录失败后的窗口状态
        with patch.object(ui.QDesktopServices,'openUrl',return_value=False),patch.object(QMessageBox,'warning') as warn:  # 模拟系统无法打开路径，记录警告
            self.win.open_dir_btn.click()  # 点击打开目录
            self.assertTrue(self.win.isVisible())  # 保留窗口以便重试
            warn.assert_called_once()  # 提示用户操作失败

    def test_install_does_not_launch_or_exit(self):  # 检查首次安装完成后是否等待用户选择
        payload=Path(self.temp.name)/'payload';payload.mkdir()  # 创建模拟安装包目录
        for name in common.PROGRAM_FILES:(payload/name).touch()  # 按所需清单放入空文件
        self.win.path_input.setText(str(self.folder))  # 把目标目录填入安装器
        self.win.stack.setCurrentIndex(0)  # 切回开始安装的页面
        with ExitStack() as stack:  # 集中管理这次安装的临时替换
            stack.enter_context(patch.object(common,'resource',return_value=payload))  # 从临时目录读取安装文件
            stack.enter_context(patch.object(common,'client_running',return_value=False))  # 模拟没有客户端正在运行
            for name in ('install_payload','write_uninstall_entry','make_shortcut'):  # 逐项隔离写文件、卸载信息和快捷方式操作
                stack.enter_context(patch.object(common,name))  # 用模拟函数代替实际系统改动
            launch=stack.enter_context(patch.object(common,'launch_client'))  # 记录是否请求启动客户端
            self.win._install()  # 执行安装按钮对应的流程
            self.assertEqual(self.win.stack.currentIndex(),1)  # 安装后应切到成功页
            self.assertTrue(self.win.isVisible())  # 窗口应等用户操作
            launch.assert_not_called()  # 不能自动拉起程序
            self.assertFalse(hasattr(self.win,'launch_box'))  # 成功页不应再有旧版自动启动选项

    def test_cannot_close_during_install(self):  # 检查安装中能否误关窗口
        self.win._installing=True  # 把安装状态设为进行中
        self.win.close()  # 模拟用户关窗
        self.assertTrue(self.win.isVisible())  # 关闭请求应被拦截

    def test_upgrade_replaces_files_and_reopens_only_after_success(self):  # 检查升级失败时保留旧版，成功后再重启
        payload = Path(self.temp.name) / 'payload'  # 指定新版安装文件的位置
        payload.mkdir()  # 创建新版文件目录
        for name in common.PROGRAM_FILES:  # 按安装器的程序清单准备文件
            (self.folder / name).write_text('0.0.1')  # 在原安装目录放入旧版本内容
            (payload / name).write_text(ui.VERSION)  # 在安装包里放入当前版本内容
        user_file = self.folder / 'user.txt'  # 另放一个用户自己的文件
        user_file.write_text('keep')  # 写入方便核验的内容
        with ExitStack() as stack:  # 统一管理升级过程用到的模拟对象
            stack.enter_context(patch.object(common, 'installed_info', return_value={'location': self.folder}))  # 让安装器识别出临时目录中的旧版
            stack.enter_context(patch.object(common, 'client_running', return_value=False))  # 模拟客户端已经退出
            stack.enter_context(patch.object(common, 'resource', return_value=payload))  # 将安装资源切换到新版目录
            stack.enter_context(patch.object(common, 'write_uninstall_entry'))  # 跳过真实的系统卸载信息写入
            launch = stack.enter_context(patch.object(common.subprocess, 'Popen'))  # 记录要启动的进程，不实际运行程序
            reset = stack.enter_context(patch.object(common.subprocess, 'run', side_effect=PermissionError('locked')))  # 拦截运行请求，检查传入的参数
            worker = ui.UpgradeWorker(self.folder, ui.VERSION)  # 针对旧目录创建升级任务
            worker.run()  # 执行第一次升级
            self.assertTrue(worker.error)  # 任务应记录失败原因
            self.assertEqual((self.folder / common.EXE_NAME).read_text(), '0.0.1')  # 旧主程序应保持原样
            launch.assert_not_called()  # 失败时不应启动客户端
            reset.side_effect = None  # 解除模拟的权限故障
            worker = ui.UpgradeWorker(self.folder, ui.VERSION)  # 重新创建升级任务
            worker.run()  # 再执行一次升级
            self.assertEqual(worker.error, '')  # 这次不应有错误
            self.assertEqual((self.folder / common.EXE_NAME).read_text(), ui.VERSION)  # 主程序应已换成新版
            self.assertEqual(user_file.read_text(), 'keep')  # 用户自建文件不能被覆盖
            launch.assert_called_once()  # 成功后只允许启动一次
            self.assertEqual(launch.call_args.args[0][-1], str(self.folder / common.EXE_NAME))  # 核对重启命令指向更新后的程序

if __name__=='__main__':unittest.main()  # 直接运行脚本时执行全部安装器用例
