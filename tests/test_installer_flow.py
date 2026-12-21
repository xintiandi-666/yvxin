"""安装器行为回归：替换外部启动和系统修改操作，验证成功页按钮、失败重试及安装中关闭限制。"""  # 模拟安装和升级过程中用户能做的操作

import os,sys,tempfile,unittest  # 准备环境、临时目录和单元测试
import subprocess
import uuid
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import patch  # 临时替换被测代码的依赖
from contextlib import ExitStack, nullcontext
os.environ['QT_QPA_PLATFORM']='offscreen'  # 测试期间不在桌面显示安装器
ROOT=Path(__file__).resolve().parents[1]  # 定位项目根目录
sys.path.insert(0,str(ROOT/'installer'))  # 优先加载当前项目的安装器
from PyQt5.QtWidgets import QApplication,QMessageBox  # 创建界面并接管消息框
import installer_app as ui  # 加载安装器界面
import common  # 使用安装和卸载共用的操作
from setup_instance import setup_instance


class InstanceTests(unittest.TestCase):
    def test_distinct_processes_share_one_lock_and_release_on_exit(self):
        name = "Local\\YvxinAgent-test-" + uuid.uuid4().hex
        code = ("from setup_instance import setup_instance\n"
                f"with setup_instance({name!r}) as primary: print(int(primary))")
        def another_process():
            return subprocess.check_output([sys.executable, "-B", "-c", code],
                                           cwd=ROOT/"installer", text=True, timeout=15).strip()
        with setup_instance(name) as first:
            self.assertTrue(first)
            self.assertEqual(another_process(), "0")
        self.assertEqual(another_process(), "1")

    def test_second_setup_activates_first_without_opening_ui(self):
        for args in ([], ["--update", "D:/custom", "0.3.29"], ["--silent", "D:/custom"]):
            with self.subTest(args=args), patch.object(sys, "argv", ["setup"]+args), \
                    patch.object(ui, "setup_instance", return_value=nullcontext(False)), \
                    patch.object(ui, "run_setup") as run, patch.object(ui, "activate_setup") as activate:
                result = ui.main()
                run.assert_not_called()
                if "--silent" in args:
                    activate.assert_not_called()
                    self.assertNotEqual(result, 0)
                else:
                    activate.assert_called_once()
                    self.assertEqual(result, 0)


class InstallationLookupTests(unittest.TestCase):
    def test_registry_custom_location_and_stale_records(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "我的应用 1"
        folder.mkdir()
        for item in common.PROGRAM_FILES:
            (folder/item).write_text("0.3.28")
        reg = common.winreg
        values = {}
        def open_key(hive, key, *args):
            return nullcontext((hive,key))
        def query(key, name):
            if name not in values.get(key, {}):
                raise FileNotFoundError
            return values[key][name], reg.REG_SZ
        with patch.object(reg,"OpenKey",side_effect=open_key), \
                patch.object(reg,"QueryValueEx",side_effect=query), \
                patch.object(reg,"CreateKeyEx",side_effect=open_key), \
                patch.object(reg,"SetValueEx",side_effect=lambda k,n,_,t,v: values.setdefault(k,{}).update({n:v})), \
                patch.object(common,"default_install_dir",return_value=folder/"empty"), \
                patch.dict(os.environ,{"ProgramFiles":str(folder/"empty")}):
            common.write_uninstall_entry(folder,"0.3.27")
            self.assertEqual(common.installed_info()["version"],"0.3.28")
            values[(reg.HKEY_CURRENT_USER,common.UNINSTALL_KEY)]["InstallLocation"]=str(folder/"gone")
            self.assertEqual(common.installed_info()["location"],folder)
            (folder/"Uninstall.exe").unlink()
            self.assertFalse(common.installed_info()["complete"])
            (folder/common.EXE_NAME).unlink()
            self.assertIsNone(common.installed_info())

    def test_install_payload_cannot_downgrade_existing_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for folder, version in [(root/"old","0.3.9"),(root/"new","0.3.29")]:
                folder.mkdir()
                for name in common.PROGRAM_FILES:
                    (folder/name).write_text(version)
            with self.assertRaisesRegex(ValueError,"更高版本"):
                common.install_payload(root/"old",root/"new")
            self.assertEqual((root/"new"/"version.txt").read_text(),"0.3.29")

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

    def check_installed(self, current, latest, complete=True):
        info = dict(location=self.folder, exe=self.folder/common.EXE_NAME,
                    version=current, complete=complete)
        with patch.object(common,"installed_info",return_value=info), \
                patch.object(ui,"VERSION","0.3.29"), \
                patch.object(ui,"latest_version",return_value=latest) as fetch, \
                patch.object(ui.QThreadPool,"globalInstance") as pool:
            pool.return_value.start.side_effect=lambda task: task.run()
            self.win._check_installed()
            fetch.assert_called_once_with(current)
        self.assertEqual(self.win.stack.currentIndex(),2)
        self.assertEqual(Path(self.win.path_input.text()),self.folder)

    def test_current_shows_latest_and_uses_original_path_for_repair(self):
        self.check_installed("0.3.29.0","0.3.29")
        self.assertIn("当前安装版本为最新版",self.win.installed_text.text())
        self.assertEqual(self.win.action,"open")
        self.win.reinstall_btn.click()
        self.assertEqual(self.win.stack.currentIndex(),0)
        self.assertEqual(Path(self.win.path_input.text()),self.folder)

    def test_bundled_update_uses_original_path(self):
        self.check_installed("0.3.28","0.3.29")
        with patch.object(ui,"VERSION","0.3.29"), patch.object(common,"client_running",return_value=False), \
                patch.object(ui,"UpgradeWindow") as update:
            self.win.installed_action.click()
            update.assert_called_once_with(self.folder,"0.3.29")
            update.return_value.show.assert_called_once()

    def test_remote_newer_than_setup_delegates_to_existing_client(self):
        self.check_installed("0.3.29","0.3.30")
        with patch.object(common,"client_running",return_value=False), patch.object(common,"launch_client") as launch:
            self.win.installed_action.click()
            launch.assert_called_once_with(self.folder/common.EXE_NAME)

    def test_running_application_is_not_forcibly_closed(self):
        self.check_installed("0.3.28","0.3.29")
        with patch.object(common,"client_running",return_value=True), patch.object(common,"stop_client") as stop, \
                patch.object(QMessageBox,"information") as info, patch.object(ui,"UpgradeWindow") as update:
            self.win.installed_action.click()
            stop.assert_not_called()
            info.assert_called_once()
            update.assert_not_called()

    def test_unverified_version_does_not_claim_latest(self):
        self.check_installed("0.3.29","")
        self.assertIn("无法在线确认",self.win.installed_text.text())
        self.assertNotIn("为最新版",self.win.installed_text.text())
        self.assertFalse(self.win.retry_btn.isHidden())
        self.check_installed("0.3.28","")
        self.assertEqual(self.win.action,"update")

    def test_version_failure_and_retry_on_compact_screen(self):
        info = dict(location=self.folder, exe=self.folder/common.EXE_NAME,
                    version="0.3.29", complete=True)
        self.win.resize(600,440)
        with patch.object(ui,"VERSION","0.3.29"), patch.object(common,"installed_info",return_value=info), \
                patch.object(ui,"latest_version",side_effect=[OSError("offline"),"0.3.29"]):
            for attempt in range(2):
                if attempt:
                    self.win.retry_btn.click()
                else:
                    self.win._check_installed()
                self.assertFalse(self.win.installed_action.isEnabled())
                self.assertTrue(ui.QThreadPool.globalInstance().waitForDone(5000))
                self.app.processEvents()
                self.app.processEvents()
                self.assertTrue(self.win.installed_action.isEnabled())
                self.assertEqual(self.win.stack.currentWidget().verticalScrollBar().maximum(),0)
                self.assertIn("为最新版" if attempt else "无法在线确认",self.win.installed_text.text())

    def test_newer_install_and_incomplete_install(self):
        self.check_installed("0.4.0","0.3.29")
        self.assertTrue(self.win.reinstall_btn.isHidden())
        self.assertEqual(self.win.action,"open")
        self.check_installed("0.3.29","0.3.29",complete=False)
        self.assertEqual(self.win.action,"repair")
        self.assertNotIn("为最新版",self.win.installed_text.text())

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
            launch = stack.enter_context(patch.object(common.subprocess, 'Popen'))
            reset = stack.enter_context(patch.object(common.subprocess, 'run', side_effect=PermissionError('locked')))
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
