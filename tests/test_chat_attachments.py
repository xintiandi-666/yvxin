"""离屏验证侧栏和附件，不访问用户设置或网络。"""  # 用临时文件和模拟窗口检查聊天功能

import json  # 读写会话和请求数据
import os  # 读取系统目录和环境设置
import sys  # 取得当前解释器和启动参数
import tempfile  # 把用例写出的文件放在临时目录
import unittest  # 组织测试并核对预期结果
from pathlib import Path  # 拼接本机的文件和目录路径
from unittest.mock import Mock, patch  # 模拟外部依赖并记录调用

os.environ["QT_QPA_PLATFORM"] = "offscreen"  # 给测试进程指定独立的运行环境
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "client"))  # 从项目里的客户端目录导入模块

from PyQt5.QtCore import QUrl, Qt  # 使用界面事件、信号和定时器等基础功能
from PyQt5.QtTest import QTest  # 模拟用户操作并等待界面响应
from PyQt5.QtGui import QImage  # 处理窗口里的图标、文字和图像
from PyQt5.QtWidgets import QApplication, QFileDialog, QMenu, QPushButton  # 准备这个窗口需要的

with tempfile.TemporaryDirectory() as folder, patch("app.paths.data_dir", return_value=Path(folder)):  # 把应用数据放进临时目录
    from app import sessions, settings  # 从 app 取出这里需要的接口
    from app.agent import Agent  # 用真正的对话循环调度工具
    from app.ui.main_window import MainWindow  # 加载客户端主窗口，供后面的操作使用
    from app.ui.workspace import NameForm  # 复用项目目录和会话菜单组件
    from app.workers import AgentWorker  # 用后台线程执行对话任务


class ChatTests(unittest.TestCase):  # 在离屏窗口里验证项目和聊天操作
    @classmethod  # 这项准备工作由整组测试共用
    def setUpClass(cls):  # 所有用例共用一个 Qt 应用实例
        cls.app = QApplication.instance() or QApplication([])  # 已有 Qt 应用就复用，否则只创建一次
        cls.app.setQuitOnLastWindowClosed(False)  # 测试会反复关窗，不要跟着最后一个窗口退出

    def setUp(self):  # 给每条用例准备独立的临时目录和模拟设置
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))  # 在独立的临时目录里准备测试数据
        self.enterContext(patch.object(settings, "SETTINGS_FILE", self.root / "settings.json"))  # 让设置读写只使用临时文件
        self.enterContext(patch.object(sessions, "talk_dir", return_value=self.root))  # 用临时目录读写会话记录
        self.enterContext(patch("app.keystore.load_keys", return_value={}))  # 用空密钥表代替本机保存的密钥
        self.enterContext(patch("app.keystore.get_key", return_value=""))  # 读取测试密钥，不使用本机保存的密钥
        self.win = self.window(dict(settings.DEFAULTS, theme="light", working_dir=str(self.root), sidebar_width=260))  # 按测试设置创建一个离屏主窗口

    def window(self, data):  # 按指定数据打开测试主窗口
        win = MainWindow(Mock(), {}, data)  # 给主窗口传入模拟接口，不连接线上服务
        win.session_timer.stop()  # 停止session_timer
        self.addCleanup(win.close)  # 用例结束时自动清理主窗口
        win.resize(1100, 740)  # 给主窗口调整窗口尺寸 1100
        win.show()  # 显示主窗口
        self.app.processEvents()  # 让 Qt 处理当前排队的信号和界面刷新
        return win  # 把准备好的窗口交给具体用例

    def paste_image(self):  # 模拟从系统剪贴板粘贴图片
        image = QImage(160, 100, QImage.Format_RGB32)  # 在内存里创建尺寸固定的测试图片
        image.fill(0xff223355)  # 填入已知颜色，方便核对复制结果
        self.app.clipboard().setImage(image)  # 用这张测试图模拟剪贴板内容
        self.win.input.paste()  # 让输入框走一次真实的粘贴流程
        return image  # 保留原图给后面的比较使用

    def test_startup_index_preserves_healthy_chats_among_damaged_files(self):  # 混入损坏会话后，其他记录仍然可以打开
        bad = {"encoding": b"\xff", "truncated": b"{", "shape": b'{"messages":[null]}',  # 准备不同类型的损坏会话
               "attachment": b'{"messages":[{"role":"user","content":"","attachments":[{}]}]}'}  # 再加一条附件结构错误的历史记录
        for sid, raw in bad.items():  # 按会话编号分别写入坏数据
            (self.root / (sid + ".json")).write_bytes(raw)  # 直接写字节，保留特意构造的错误编码
        old = sessions.new_session("x")  # 用选定的模型和目录准备一条新会话
        old.update(title=None, updated_at=None)  # 给旧值刷新
        sessions.save(old, touch=False)  # 把旧值保存到本机
        work = sessions.new_session("x", str(self.root))  # 用选定的模型和目录准备一条新会话
        work.update(title="healthy", pinned=True, messages=[dict(role="user", content="draft",  # 给work刷新
                    attachments=[dict(kind="image", name="lost.png", url="data:image/png;base64,a")])])  # 给正常记录附上需要检查的预览数据
        sessions.save(work)  # 把work保存到本机
        win = self.window(dict(settings.DEFAULTS))  # 让主窗口启动时读到刚准备的会话
        items = sessions.list_sessions()  # 从磁盘重新生成一次会话索引
        self.assertEqual([item["id"] for item in items], [work["id"], old["id"]])  # 列表里只保留两条可用的会话，置顶项排在前面
        self.assertEqual(items[0]["working_dir"], str(self.root))  # 工作会话要记住自己的目录
        self.assertTrue(items[0]["pinned"])  # 恢复后仍然置顶
        self.assertEqual(win.top_title.text(), "healthy")  # 窗口标题取自正常的会话
        self.assertIn("draft", win.chat.toPlainText())  # 聊天区要能看到之前保存的草稿
        self.assertFalse(win.chat.images)  # 这里没有要恢复的图片
        for sid, raw in bad.items():  # 逐个核对原来损坏的文件没有被改写
            self.assertIsNone(sessions.load(sid))  # 损坏的会话应当加载失败
            self.assertEqual((self.root / (sid + ".json")).read_bytes(), raw)  # 读取失败也不能覆盖原始文件

    def test_sidebar_reopen_and_icons(self):  # 检查折叠侧栏后还能展开，图标能随外观刷新
        win = self.win  # 先记下当前的主窗口
        before = win.splitter.sizes()[0]  # 先记下折叠前的侧栏宽度
        self.assertEqual(before, 260)  # 侧栏初始宽度为 260 像素
        win.input.setPlainText("保留草稿")  # 给输入框写入纯文本
        win.hide_sidebar_btn.click()  # 模拟用户点击收起侧栏按钮
        self.app.processEvents()  # 让 Qt 处理当前排队的信号和界面刷新
        self.assertTrue(win.show_sidebar_btn.isVisible())  # 收起后要留一个展开按钮
        self.assertEqual(win.splitter.sizes()[0], 0)  # 收起的侧栏不占聊天区宽度
        self.assertTrue(settings.load()["sidebar_hidden"])  # 保存侧栏的收起状态
        reopened = self.window(settings.load())  # 用刚保存过的设置再开一个窗口
        self.assertTrue(reopened.sidebar.isHidden())  # 重开窗口后侧栏仍然收起
        reopened.show_sidebar_btn.click()  # 模拟用户点击展开侧栏按钮
        self.app.processEvents()  # 让 Qt 处理当前排队的信号和界面刷新
        self.assertEqual(reopened.splitter.sizes()[0], before)  # 展开后恢复之前的宽度
        self.assertFalse(settings.load()["sidebar_hidden"])  # 展开状态也要写回设置
        win.show_sidebar_btn.click()  # 模拟用户点击展开侧栏按钮
        self.assertEqual(win.input.toPlainText(), "保留草稿")  # 切换界面后保留未发送的文字
        self.assertEqual(win.send_btn.palette().button().color().name(), "#26251e")  # 核对切换前发送按钮的底色
        avatars = [widget for widget, icon, _ in win.sidebar_icons if icon == "user" and not isinstance(widget, QPushButton)]  # 找出侧栏和菜单里展示头像的控件
        self.assertEqual(len(avatars), 2)  # 对话双方各有一个头像
        before = avatars[0].pixmap().toImage()  # 记录切换主题之前的头像
        win._set_theme("dark")  # 切成深色模式，检查图标能否一起换色
        self.app.processEvents()  # 让 Qt 处理当前排队的信号和界面刷新
        self.assertEqual(win.send_btn.palette().button().color().name(), "#4b6188")  # 切换后发送按钮要用新主题色
        self.assertNotEqual(before, avatars[0].pixmap().toImage())  # 头像也要跟着主题重画
        for widget, _, _ in win.sidebar_icons:  # 逐一核对登记在侧栏里的图标控件
            if isinstance(widget, QPushButton):  # 按钮的图标和图片标签需要分开检查
                self.assertFalse(widget.icon().isNull())  # 检查按钮上的图标已正常加载
            else:  # 其余情况走下面的处理
                self.assertFalse(widget.pixmap().isNull())  # 检查标签上的图片能正常显示

    def test_switch_directory_cancel_and_busy(self):  # 取消选择或忙碌时不能误切到别的目录
        win = self.win  # 先记下当前的主窗口
        dest = self.root / ("目录" * 23)  # 准备一个名称很长的目录，检查窄窗口下的显示
        dest.mkdir()  # 在临时目录里建好测试文件夹
        with patch.object(QFileDialog, "getExistingDirectory", side_effect=[str(dest), ""]) as picker:  # 模拟用户选择目录或取消选择
            win._choose_workdir()  # 第一次模拟从系统对话框里选中目录
            win._choose_workdir()  # 再打开一次，检查取消选择时的处理
            win._set_busy(True)  # 模拟有任务正在运行
            win.add_workdir_btn.click()  # 模拟用户点击添加目录按钮
            self.assertEqual(picker.call_count, 2)  # 忙碌时再点一次也不会打开目录选择框
            self.assertFalse(win.project_btn.isEnabled())  # 任务进行中禁用项目切换
            win._set_busy(False)  # 解除忙碌状态后再检查目录设置
        self.assertEqual(settings.load()["working_dir"], str(dest))  # 新目录要写入本地设置
        self.assertEqual(win.project_btn.toolTip(), str(dest))  # 鼠标悬停时显示完整目录
        self.assertEqual(win.settings["projects"], [str(dest), str(self.root)])  # 最近选的项目排在原目录前面
        win._set_context(str(dest / "missing"))  # 把当前会话切到选择的模式和目录
        self.assertEqual(win.settings["working_dir"], str(dest))  # 取消选择后继续使用当前目录

    def test_add_menu_files_folder_and_remove(self):  # 检查加号菜单怎样添加和移除附件
        win = self.win  # 先记下当前的主窗口
        folder = self.root / "docs"  # 为文件夹附件建一个临时目录
        folder.mkdir()  # 在临时目录里建好测试文件夹
        (folder / ".env").write_text("hidden")  # 用测试文件模拟不应出现在清单里的隐藏项
        (folder / "other").write_text("do not read")  # 再放一个普通条目作为对照
        first, second = self.root / "a.txt", self.root / "b.txt"  # 准备两份独立的文件附件
        first.write_text("text a")  # 在临时目录里准备测试要读取的文件
        second.write_text("text b")  # 在临时目录里准备测试要读取的文件
        choices = iter([0, 1])  # 按预定顺序分别选择两个菜单入口

        def menu_action(menu, pos):  # 在测试里代替用户选择菜单项
            self.assertEqual([a.text() for a in menu.actions()], ["添加", "添加文件", "添加文件夹"])  # 检查添加菜单的三个选项和顺序
            menu_items = menu.actions()[1:]  # 从实际弹出的菜单里取得选项
            self.assertTrue(all(a.shortcut().isEmpty() for a in menu_items))  # 菜单项不应占用键盘快捷键
            return menu_items[next(choices)]  # 每次返回一个预设选择，模拟用户点击

        # 模拟从菜单里点选一项
        # 模拟一次选中多个文件
        with patch.object(QMenu, "exec_", menu_action), \
                patch.object(QFileDialog, "getOpenFileNames", return_value=([str(first), str(second)], "")), \
                patch.object(QFileDialog, "getExistingDirectory", return_value=str(folder)):  # 模拟用户选择目录或取消选择
            win.attach_btn.click()  # 模拟用户点击附件按钮
            win.attach_btn.click()  # 模拟用户点击附件按钮
        self.assertEqual(win.settings["working_dir"], str(self.root))  # 添加附件不能改变工作目录
        self.assertTrue(win.attachments.isVisible())  # 选完文件后显示附件栏
        parts = win.attachments.prepare(self.root)  # 读取发送前真正准备的附件内容
        self.assertEqual([x["context"] for x in parts], ["text a", "text b", "other"])  # 按顺序核对读到的文件内容
        self.assertEqual(parts[-1]["relative"], "docs")  # 文件夹用相对路径标明来源
        win.attachments.items[0]["card"].findChild(QPushButton, "RemoveAttachment").click()  # 模拟点击第一条附件上的移除按钮
        self.assertEqual(len(win.attachments.items), 2)  # 移除一个附件后还剩两个
        win._new_session()  # 新会话不能继承上一条消息的附件
        self.assertFalse(win.attachments.isVisible())  # 清空后收起附件栏

    def test_text_image_only_and_history_copy(self):  # 检查只发文字或图片，以及从历史消息复制图片
        win = self.win  # 先记下当前的主窗口
        self.app.clipboard().setText("文字")  # 把普通文字送到剪贴板
        win.input.paste()  # 通过输入框粘贴，确认纯文本还能正常输入
        image = self.paste_image()  # 接着粘贴一张可以对照原图的图片
        self.assertEqual(win.input.toPlainText(), "文字")  # 粘贴文字时写入输入框
        win.input.clear()  # 清空输入框
        win.api.preflight.return_value = {"route": "api_key"}  # 模拟发送前检查通过
        with patch("app.ui.main_window.AgentWorker") as worker:  # 拦下后台任务，检查图片实际是怎么传进去的
            win._send()  # 按当前输入内容尝试发送一次消息
            worker.return_value.start.assert_called_once()  # 只发图片也应启动一次任务
            parts = worker.call_args.kwargs["attachments"]  # 从后台任务的实际调用参数中取出附件
            self.assertEqual(worker.call_args.args[2], "")  # 只发图片时正文为空
            self.assertFalse(win.attachments.isVisible())  # 发送完收起附件栏
            win.worker = None  # 先留出位置存放后台任务
        win.session["messages"] = [dict(role="user", content="", attachments=parts)]  # 把带图的用户消息写到历史记录中
        sessions.save(win.session)  # 把会话保存到本机
        win._reload_session_list(win.session["id"])  # 重新载入会话，检查历史缩略图能否还原
        self.app.processEvents()  # 让 Qt 处理当前排队的信号和界面刷新
        self.assertIn("粘贴的图片", win.chat.toPlainText())  # 聊天记录里标出粘贴的图片
        self.assertNotIn("base64", win.chat.toPlainText())  # 聊天区不要显示图片编码
        self.app.clipboard().clear()  # 清空测试剪贴板，避免影响后续用例
        win.chat.anchorClicked.emit(QUrl("attachment:0"))  # 通知监听anchorClicked的窗口更新状态
        self.assertEqual(self.app.clipboard().image().pixel(1, 1), image.pixel(1, 1))  # 复制回剪贴板后核对同一位置的像素

    def test_multimodal_request_and_followup(self):  # 检查图片只跟随对应的那一轮问题发送
        win = self.win  # 先记下当前的主窗口
        self.paste_image()  # 先粘贴一张图作为多模态输入
        path = self.root / "test.txt"  # 再准备一份本地文本文件
        path.write_text("sample")  # 在临时目录里准备测试要读取的文件
        win.attachments.add_paths([path])  # 把文件和刚才的图片放到同一条消息里
        parts = win.attachments.prepare(self.root)  # 按当前项目整理附件，检查相对路径
        history = []  # 先留出位置存放聊天记录
        agent = Agent(self.root, "gpt-5-mini", "api_key")  # 创建绑定临时项目目录的智能体
        tool_call = dict(type="tool_calls", calls=[dict(function=dict(name="list_dir", arguments="{}"))])  # 模拟模型请求列出本机目录
        with patch.object(agent, "_stream", side_effect=[[tool_call], [], []]) as stream:  # 按测试顺序返回模型的分段回复
            list(agent.run(history, "请看图", parts))  # 先发一轮带附件的请求
            list(agent.run(history, "继续"))  # 再追问一次，检查图片有没有被重复发送
        first, second, followup = [c.args[0] for c in stream.call_args_list]  # 取出首轮、工具回传和追问时的请求
        for request in (first, second):  # 首轮和工具回传都属于同一个任务
            user = next(msg for msg in request if msg["role"] == "user")  # 找到第一条用户问题，检查图文顺序
            self.assertNotIn("attachments", user)  # 发给模型的消息不再保留本地附件字段
            text, image = user["content"]  # 把文字和图片部分拆开分别核对
            self.assertIn("请看图", text["text"])  # 保留用户原本的问题
            self.assertIn("sample", text["text"])  # 把示例文件的内容一起发给模型
            self.assertTrue(image["image_url"]["url"].startswith("data:image/png;base64,"))  # 图片要按 PNG 数据地址传给模型
        self.assertNotIn("base64", json.dumps(followup))  # 后续请求不要重复发送图片编码
        self.assertEqual(history[0]["content"], "请看图")  # 整理请求时保留历史记录中的原文
        self.assertEqual(history[0]["attachments"], parts)  # 原始附件也应留在本地历史里

    def test_large_images_fit_proxy_and_keep_draft_on_failed_preflight(self):  # 检查大图压缩和发送失败后草稿是否保留
        win = self.win  # 先记下当前的主窗口
        # 高噪点图片无法依靠 PNG 轻易压缩，需要走缩图或 JPEG 分支。
        image = QImage(os.urandom(800 * 600 * 3), 800, 600, QImage.Format_RGB888).copy()  # 用不容易压缩的随机像素模拟大图
        for _ in range(6):  # 一次用满六个附件名额
            win.attachments.add_image(image)  # 把测试图加到当前草稿中
        win.input.setPlainText("请查看")  # 给输入框写入纯文本
        parts = win.attachments.prepare(self.root)  # 查看压缩后实际送给接口的图片内容
        self.assertEqual(len(parts), 6)  # 六张图片都应保留下来
        self.assertLess(len(json.dumps(parts)), 760000)  # 压缩后整组附件要控制在请求大小上限内
        win.api.preflight.side_effect = RuntimeError("offline")  # 故意让预检查失败，确认草稿不会被清空
        win._send()  # 按当前输入内容尝试发送一次消息
        self.assertEqual(win.input.toPlainText(), "请查看")  # 发送前检查失败时保留草稿
        self.assertEqual(len(win.attachments.items), 6)  # 附件也要留给用户重试
        self.assertIsNone(win.worker)  # 检查未通过时不能启动任务

    def test_project_create_existing_and_cancel(self):  # 覆盖新建目录、选择已有目录和取消三种操作
        win = self.win  # 先记下当前的主窗口
        with patch.object(Path, "home", return_value=self.root):  # 测试时使用临时主目录
            win.add_workdir_btn.click()  # 模拟用户点击添加目录按钮
            form = win.overlay.findChild(NameForm)  # 取到弹层里的项目表单
            self.assertTrue(form.isVisible())  # 打开创建项目的表单
            for name in ("..", "../escape", "a/b", "NUL", "bad:", " "):  # 依次输入上级路径、非法名称等边界值
                form.name.setText(name)  # 更新名称上显示的文字
                form.confirm.click()  # 模拟用户点击确认按钮
                self.assertTrue(form.error.isVisible())  # 输入不合法时在表单里说明原因
            folder = self.root / "示例"  # 在临时主目录里检查新项目的实际位置
            form.name.setText("示例")  # 让名称显示“示例”
            self.assertFalse(folder.exists())  # 确认前不能创建目录
            form.confirm.click()  # 模拟用户点击确认按钮
            self.assertTrue(folder.is_dir())  # 确认后在磁盘上创建项目文件夹
            self.assertEqual(sessions.workdir(win.session), str(folder))  # 把会话绑定到刚创建的目录
            self.assertTrue(win.work_mode_btn.isChecked())  # 新建项目后切换到工作模式
            (folder / "keep").write_text("original")  # 放一个已存在的文件，确保添加目录不覆盖内容
            win.add_workdir_btn.click()  # 模拟用户点击添加目录按钮
            form = win.overlay.findChild(NameForm)  # 重新取出表单，模拟选择已有文件夹
            form.name.setText("示例")  # 让名称显示“示例”
            form.confirm.click()  # 模拟用户点击确认按钮
            self.assertTrue(form.error.isVisible())  # 已有目录不合要求时显示提示
            with patch.object(QFileDialog, "getExistingDirectory", return_value=str(folder)):  # 模拟用户选择目录或取消选择
                form.browse.click()  # 模拟用户点击浏览按钮
            form.name.setText("新别名")  # 让名称显示“新别名”
            form.confirm.click()  # 模拟用户点击确认按钮
            self.assertEqual((folder / "keep").read_text(), "original")  # 使用已有目录时不覆盖里面的文件
            self.assertEqual(settings.load()["project_names"][str(folder)], "新别名")  # 把别名和实际路径一起保存
            self.assertFalse((self.root / "新别名").exists())  # 改别名不会在磁盘上另建目录
            win.add_workdir_btn.click()  # 模拟用户点击添加目录按钮
            form = win.overlay.findChild(NameForm)  # 最后再打开表单，检查取消不会新建项目
            form.name.setText("不要新建")  # 让名称显示“不要新建”
            QTest.keyClick(form.name, Qt.Key_Escape)  # 模拟用户按键操作名称
            self.assertFalse((self.root / "不要新建").exists())  # 取消后不创建新文件夹
            self.assertFalse(win.overlay.isVisible())  # 关闭表单时一起收起遮罩

    def test_grouping_mode_and_folds(self):  # 核对项目分组、模式和折叠状态是否正确保存
        win = self.win  # 先记下当前的主窗口
        a = self.root / "A"  # 为第一个项目准备独立目录
        b = self.root / "B"  # 第二个项目用来检查会话会不会串组
        a.mkdir()  # 在临时目录里建好测试文件夹
        b.mkdir()  # 在临时目录里建好测试文件夹
        win._new_session()  # 新建一条不绑定项目的普通对话
        chat = win.session["id"]  # 保留普通对话的编号供回切时核对
        self.assertTrue(win.chat_mode_btn.isChecked())  # 普通聊天默认选中对话模式
        win._new_session(directory=str(b))  # 给另一个项目创建专属会话
        other = win.session["id"]  # 记下这个项目下会话的编号
        win._new_session()  # 回到普通对话后再测试切换模式
        win.input.setPlainText("draft")  # 给输入框写入纯文本
        # 模拟从菜单里点选一项
        with patch.object(QMenu, "exec_", lambda menu, pos: menu.actions()[-2]), \
                patch.object(QFileDialog, "getExistingDirectory", return_value=str(a)):  # 模拟用户选择目录或取消选择
            win.project_btn.click()  # 模拟用户点击项目按钮
        sid = win.session["id"]  # 记录切到工作模式后的会话编号
        self.assertEqual(win.input.toPlainText(), "draft")  # 切换模式时保留草稿
        self.app.processEvents()  # 让 Qt 处理当前排队的信号和界面刷新
        groups = win.session_list.groups  # 取得侧栏按目录整理出的分组
        self.assertEqual(groups[str(a)][-1][0].data(Qt.UserRole), sid)  # 第一个目录下应列出对应会话
        self.assertEqual(groups[str(b)][-1][0].data(Qt.UserRole), other)  # 第二个目录下应列出另一条会话
        button = groups[str(a)][0]  # 找到第一个项目的折叠按钮
        QTest.mouseClick(button, Qt.LeftButton)  # 模拟用户点击按钮
        self.assertTrue(groups[str(a)][-1][0].isHidden())  # 折叠后隐藏第一个项目的会话
        self.assertFalse(groups[str(b)][-1][0].isHidden())  # 第二个项目仍然展开
        self.assertEqual(win.session["id"], sid)  # 折叠分组不能切换正在看的会话
        self.assertIn(str(a), settings.load()["collapsed_projects"])  # 记住刚刚折叠的项目
        QTest.mouseClick(button, Qt.LeftButton)  # 模拟用户点击按钮
        self.assertFalse(groups[str(a)][-1][0].isHidden())  # 展开后重新显示该会话
        win.chat_mode_btn.click()  # 模拟用户点击聊天模式按钮
        self.assertEqual(sessions.workdir(sessions.load(sid)), "")  # 切回对话模式后解除目录绑定
        self.assertEqual(len(win.session_list.groups[str(a)][-1]), 0)  # 原项目下不再列出这条会话
        self.assertTrue(win.perm_btn.isHidden())  # 对话模式不显示文件操作权限
        win.work_mode_btn.click()  # 模拟用户点击work_mode_btn
        self.assertEqual(sessions.workdir(sessions.load(sid)), str(a))  # 重新绑定后保存第一个项目的路径
        win._reload_session_list(other)  # 重新读取列表并选中指定会话
        self.assertEqual(win.project_btn.toolTip(), str(b))  # 切换项目后提示第二个目录
        win._reload_session_list(chat)  # 再切回另一条会话，核对之前的模式
        self.assertTrue(win.chat_mode_btn.isChecked())  # 回到普通会话时选中对话模式

    def test_session_menu_targets_clicked_session(self):  # 右键操作要作用到点击的会话，不能误改当前会话
        win = self.win  # 先记下当前的主窗口
        win._new_session(directory=str(self.root))  # 先在项目中创建要被右键操作的记录
        sid = win.session["id"]  # 记下目标会话的编号
        win.session["messages"] = [{"role":"user","content":"question"},{"role":"assistant","content":"answer"}]  # 给目标会话放入可复制的聊天内容
        sessions.save(win.session)  # 把会话保存到本机
        win._new_session()  # 再创建另一条会话作为当前选中项
        active = win.session["id"]  # 保存当前选中项，确保操作不会误伤它

        def pick(label):  # 按标题找到所需的菜单项
            self.app.processEvents()  # 让 Qt 处理当前排队的信号和界面刷新
            row = win.session_list.groups[str(self.root)][-1][0]  # 定位真正被右键点击的那一行
            def choose(menu, pos):  # 模拟用户在菜单中确认选择
                actions = menu.actions()  # 取出会话菜单的第一层操作
                self.assertNotIn("归档", [a.text() for a in actions])  # 菜单里不提供归档选项
                choices = actions + actions[2].menu().actions()  # 复制命令在子菜单中，也要一起查找
                return next(a for a in choices if a.text() == label)  # 按按钮文字选中本轮测试需要的操作
            with patch.object(QMenu, "exec_", choose):  # 模拟从菜单里点选一项
                win._session_menu(win.session_list.visualItemRect(row).center())  # 从这条记录所在的位置打开菜单
        pick("置顶")  # 先模拟把目标会话置顶
        self.assertTrue(sessions.load(sid)["pinned"])  # 置顶的是右键点到的会话
        pick("取消置顶")  # 再取消置顶，检查能否还原顺序
        self.assertFalse(sessions.load(sid)["pinned"])  # 再次操作取消置顶
        pick("重命名")  # 打开目标会话的重命名表单
        form = win.overlay.findChild(NameForm)  # 取出表单，准备输入新标题
        form.name.setText("订单修复")  # 让名称显示“订单修复”
        form.confirm.click()  # 模拟用户点击确认按钮
        self.assertEqual(sessions.load(sid)["title"], "订单修复")  # 新标题应保存到对应会话
        pick("复制工作目录")  # 检查复制出来的是目标项目的路径
        self.assertEqual(self.app.clipboard().text(), str(self.root))  # 复制目录时拿到完整路径
        pick("复制聊天内容")  # 再检查剪贴板里的聊天内容来自目标会话
        self.assertEqual(self.app.clipboard().text(), "我：question\n\nAgent：answer")  # 复制对话时按角色和顺序分段
        self.assertEqual(win.session["id"], active)  # 菜单操作结束后仍停留在原会话

    def test_chat_ignores_tool_requests_and_old_work_results(self):  # 普通对话应忽略工具请求和之前的工作结果
        legacy = {"messages": []}  # 构造一条没有工作目录字段的旧对话
        worker = AgentWorker(None, legacy, "", "", "", "", str(self.root), True)  # 用旧对话创建任务，不能沿用全局目录
        self.assertIsNone(worker.root)  # 对话任务没有工作目录
        history = [{"role":"user","content":"old"},  # 准备一段以前在工作模式里的提问
                   {"role":"assistant","content":None,"tool_calls":[{"id":"call"}]},  # 其中包含模型以前发出的工具请求
                   {"role":"tool","content":"private-output","tool_call_id":"call"}]  # 也放入对应的历史工具结果
        with patch("app.agent.ToolRunner") as runner:  # 拦截本地工具调用，检查有没有越过对话模式的限制
            chat = Agent(None, "gpt-5-mini", "api_key")  # 这次切到无项目的对话模式
            self.assertFalse(chat.tools)  # 对话模式不给模型提供工具
            with patch.object(chat, "_stream", return_value=[  # 按测试顺序返回模型的分段回复
                    dict(type="tool_calls", calls=[dict(function=dict(name="list_dir"))])]) as stream:  # 模拟模型仍然请求调用本地工具
                result = list(chat.run(history, "hello"))  # 单独复制一份结果，方便后面修改
            request = json.dumps(stream.call_args.args[0])  # 把实际发出的请求转成文字，检查是否残留工具内容
            self.assertNotIn("private-output", request)  # 请求里不能带上之前的工具输出
            self.assertNotIn("tool_calls", request)  # 历史工具调用也要过滤掉
            self.assertEqual(result[-1]["type"], "error")  # 模型仍然要求调用工具时返回错误
            self.assertFalse(chat._execute("read_file", {"path":"a"})[1])  # 直接请求读文件也应失败
            runner.assert_not_called()  # 整个过程不能调用本机执行器

    def test_worker_scope_and_unavailable_directory(self):  # 检查任务使用的目录范围和目录失效后的处理
        win = self.win  # 先记下当前的主窗口
        win._set_context(str(self.root))  # 把当前会话切到选择的模式和目录
        win.api.preflight.return_value = {"route":"api_key"}  # 模拟账号和模型都能通过预检查
        win.input.setPlainText("hello")  # 给输入框写入纯文本
        with patch.object(AgentWorker, "start"):  # 接管启动动作，避免真正运行后台任务
            win._send()  # 按当前输入内容尝试发送一次消息
            self.assertEqual(win.worker.root, str(self.root))  # 工作任务只使用选定的目录
            self.assertFalse(win.chat_mode_btn.isEnabled())  # 执行期间不允许切回对话模式
            win.worker = None  # 先留出位置存放后台任务
            win._set_busy(False)  # 清理模拟任务留下的忙碌状态
            win.session["working_dir"] = str(self.root / "missing")  # 把工作目录改成一个已失效的路径
            win.input.setPlainText("keep")  # 给输入框写入纯文本
            win._send()  # 按当前输入内容尝试发送一次消息
            self.assertIsNone(win.worker)  # 目录不可用时不启动任务
            self.assertEqual(win.input.toPlainText(), "keep")  # 发送失败时保留原文
            win.chat_mode_btn.click()  # 模拟用户点击聊天模式按钮
            win._send()  # 按当前输入内容尝试发送一次消息
            self.assertIsNone(win.worker.root)  # 切回对话模式后任务不再绑定目录
            win.worker = None  # 先留出位置存放后台任务

