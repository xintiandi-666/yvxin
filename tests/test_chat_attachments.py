"""离屏验证侧栏和附件，不访问用户设置或网络。"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "client"))

from PyQt5.QtCore import QUrl, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import QApplication, QFileDialog, QMenu, QPushButton

with tempfile.TemporaryDirectory() as folder, patch("app.paths.data_dir", return_value=Path(folder)):
    from app import sessions, settings
    from app.agent import Agent
    from app.ui.main_window import MainWindow
    from app.ui.workspace import NameForm
    from app.workers import AgentWorker


class ChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(settings, "SETTINGS_FILE", self.root / "settings.json"))
        self.enterContext(patch.object(sessions, "talk_dir", return_value=self.root))
        self.enterContext(patch("app.keystore.load_keys", return_value={}))
        self.enterContext(patch("app.keystore.get_key", return_value=""))
        self.win = self.window(dict(settings.DEFAULTS, theme="light", working_dir=str(self.root), sidebar_width=260))

    def window(self, data):
        win = MainWindow(Mock(), {}, data)
        win.session_timer.stop()
        self.addCleanup(win.close)
        win.resize(1100, 740)
        win.show()
        self.app.processEvents()
        return win

    def paste_image(self):
        image = QImage(160, 100, QImage.Format_RGB32)
        image.fill(0xff223355)
        self.app.clipboard().setImage(image)
        self.win.input.paste()
        return image

    def test_startup_index_preserves_healthy_chats_among_damaged_files(self):
        bad = {"encoding": b"\xff", "truncated": b"{", "shape": b'{"messages":[null]}',
               "attachment": b'{"messages":[{"role":"user","content":"","attachments":[{}]}]}'}
        for sid, raw in bad.items():
            (self.root / (sid + ".json")).write_bytes(raw)
        old = sessions.new_session("x")
        old.update(title=None, updated_at=None)
        sessions.save(old, touch=False)
        work = sessions.new_session("x", str(self.root))
        work.update(title="healthy", pinned=True, messages=[dict(role="user", content="draft",
                    attachments=[dict(kind="image", name="lost.png", url="data:image/png;base64,a")])])
        sessions.save(work)
        win = self.window(dict(settings.DEFAULTS))
        items = sessions.list_sessions()
        self.assertEqual([item["id"] for item in items], [work["id"], old["id"]])
        self.assertEqual(items[0]["working_dir"], str(self.root))
        self.assertTrue(items[0]["pinned"])
        self.assertEqual(win.top_title.text(), "healthy")
        self.assertIn("draft", win.chat.toPlainText())
        self.assertFalse(win.chat.images)
        for sid, raw in bad.items():
            self.assertIsNone(sessions.load(sid))
            self.assertEqual((self.root / (sid + ".json")).read_bytes(), raw)

    def test_sidebar_reopen_and_icons(self):
        win = self.win
        before = win.splitter.sizes()[0]
        self.assertEqual(before, 260)
        win.input.setPlainText("保留草稿")
        win.hide_sidebar_btn.click()
        self.app.processEvents()
        self.assertTrue(win.show_sidebar_btn.isVisible())
        self.assertEqual(win.splitter.sizes()[0], 0)
        self.assertTrue(settings.load()["sidebar_hidden"])
        reopened = self.window(settings.load())
        self.assertTrue(reopened.sidebar.isHidden())
        reopened.show_sidebar_btn.click()
        self.app.processEvents()
        self.assertEqual(reopened.splitter.sizes()[0], before)
        self.assertFalse(settings.load()["sidebar_hidden"])
        win.show_sidebar_btn.click()
        self.assertEqual(win.input.toPlainText(), "保留草稿")
        self.assertEqual(win.send_btn.palette().button().color().name(), "#26251e")
        avatars = [widget for widget, icon, _ in win.sidebar_icons if icon == "user" and not isinstance(widget, QPushButton)]
        self.assertEqual(len(avatars), 2)
        before = avatars[0].pixmap().toImage()
        win._set_theme("dark")
        self.app.processEvents()
        self.assertEqual(win.send_btn.palette().button().color().name(), "#4b6188")
        self.assertNotEqual(before, avatars[0].pixmap().toImage())
        for widget, _, _ in win.sidebar_icons:
            if isinstance(widget, QPushButton):
                self.assertFalse(widget.icon().isNull())
            else:
                self.assertFalse(widget.pixmap().isNull())

    def test_switch_directory_cancel_and_busy(self):
        win = self.win
        dest = self.root / ("目录" * 23)
        dest.mkdir()
        with patch.object(QFileDialog, "getExistingDirectory", side_effect=[str(dest), ""]) as picker:
            win._choose_workdir()
            win._choose_workdir()
            win._set_busy(True)
            win.add_workdir_btn.click()
            self.assertEqual(picker.call_count, 2)
            self.assertFalse(win.project_btn.isEnabled())
            win._set_busy(False)
        self.assertEqual(settings.load()["working_dir"], str(dest))
        self.assertEqual(win.project_btn.toolTip(), str(dest))
        self.assertEqual(win.settings["projects"], [str(dest), str(self.root)])
        win._set_context(str(dest / "missing"))
        self.assertEqual(win.settings["working_dir"], str(dest))

    def test_add_menu_files_folder_and_remove(self):
        win = self.win
        folder = self.root / "docs"
        folder.mkdir()
        (folder / ".env").write_text("hidden")
        (folder / "other").write_text("do not read")
        first, second = self.root / "a.txt", self.root / "b.txt"
        first.write_text("text a")
        second.write_text("text b")
        choices = iter([0, 1])

        def menu_action(menu, pos):
            self.assertEqual([a.text() for a in menu.actions()], ["添加", "添加文件", "添加文件夹"])
            menu_items = menu.actions()[1:]
            self.assertTrue(all(a.shortcut().isEmpty() for a in menu_items))
            return menu_items[next(choices)]

        with patch.object(QMenu, "exec_", menu_action), \
                patch.object(QFileDialog, "getOpenFileNames", return_value=([str(first), str(second)], "")), \
                patch.object(QFileDialog, "getExistingDirectory", return_value=str(folder)):
            win.attach_btn.click()
            win.attach_btn.click()
        self.assertEqual(win.settings["working_dir"], str(self.root))
        self.assertTrue(win.attachments.isVisible())
        parts = win.attachments.prepare(self.root)
        self.assertEqual([x["context"] for x in parts], ["text a", "text b", "other"])
        self.assertEqual(parts[-1]["relative"], "docs")
        win.attachments.items[0]["card"].findChild(QPushButton, "RemoveAttachment").click()
        self.assertEqual(len(win.attachments.items), 2)
        win._new_session()
        self.assertFalse(win.attachments.isVisible())

    def test_text_image_only_and_history_copy(self):
        win = self.win
        self.app.clipboard().setText("文字")
        win.input.paste()
        image = self.paste_image()
        self.assertEqual(win.input.toPlainText(), "文字")
        win.input.clear()
        win.api.preflight.return_value = {"route": "api_key"}
        with patch("app.ui.main_window.AgentWorker") as worker:
            win._send()
            worker.return_value.start.assert_called_once()
            parts = worker.call_args.kwargs["attachments"]
            self.assertEqual(worker.call_args.args[2], "")
            self.assertFalse(win.attachments.isVisible())
            win.worker = None
        win.session["messages"] = [dict(role="user", content="", attachments=parts)]
        sessions.save(win.session)
        win._reload_session_list(win.session["id"])
        self.app.processEvents()
        self.assertIn("粘贴的图片", win.chat.toPlainText())
        self.assertNotIn("base64", win.chat.toPlainText())
        self.app.clipboard().clear()
        win.chat.anchorClicked.emit(QUrl("attachment:0"))
        self.assertEqual(self.app.clipboard().image().pixel(1, 1), image.pixel(1, 1))

    def test_multimodal_request_and_followup(self):
        win = self.win
        self.paste_image()
        path = self.root / "test.txt"
        path.write_text("sample")
        win.attachments.add_paths([path])
        parts = win.attachments.prepare(self.root)
        history = []
        agent = Agent(self.root, "gpt-5-mini", "api_key")
        tool_call = dict(type="tool_calls", calls=[dict(function=dict(name="list_dir", arguments="{}"))])
        with patch.object(agent, "_stream", side_effect=[[tool_call], [], []]) as stream:
            list(agent.run(history, "请看图", parts))
            list(agent.run(history, "继续"))
        first, second, followup = [c.args[0] for c in stream.call_args_list]
        for request in (first, second):
            user = next(msg for msg in request if msg["role"] == "user")
            self.assertNotIn("attachments", user)
            text, image = user["content"]
            self.assertIn("请看图", text["text"])
            self.assertIn("sample", text["text"])
            self.assertTrue(image["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertNotIn("base64", json.dumps(followup))
        self.assertEqual(history[0]["content"], "请看图")
        self.assertEqual(history[0]["attachments"], parts)

    def test_large_images_fit_proxy_and_keep_draft_on_failed_preflight(self):
        win = self.win
        # 高噪点图片无法依靠 PNG 轻易压缩，需要走缩图或 JPEG 分支。
        image = QImage(os.urandom(800 * 600 * 3), 800, 600, QImage.Format_RGB888).copy()
        for _ in range(6):
            win.attachments.add_image(image)
        win.input.setPlainText("请查看")
        parts = win.attachments.prepare(self.root)
        self.assertEqual(len(parts), 6)
        self.assertLess(len(json.dumps(parts)), 760000)
        win.api.preflight.side_effect = RuntimeError("offline")
        win._send()
        self.assertEqual(win.input.toPlainText(), "请查看")
        self.assertEqual(len(win.attachments.items), 6)
        self.assertIsNone(win.worker)

    def test_project_create_existing_and_cancel(self):
        win = self.win
        with patch.object(Path, "home", return_value=self.root):
            win.add_workdir_btn.click()
            form = win.overlay.findChild(NameForm)
            self.assertTrue(form.isVisible())
            for name in ("..", "../escape", "a/b", "NUL", "bad:", " "):
                form.name.setText(name)
                form.confirm.click()
                self.assertTrue(form.error.isVisible())
            folder = self.root / "示例"
            form.name.setText("示例")
            self.assertFalse(folder.exists())
            form.confirm.click()
            self.assertTrue(folder.is_dir())
            self.assertEqual(sessions.workdir(win.session), str(folder))
            self.assertTrue(win.work_mode_btn.isChecked())
            (folder / "keep").write_text("original")
            win.add_workdir_btn.click()
            form = win.overlay.findChild(NameForm)
            form.name.setText("示例")
            form.confirm.click()
            self.assertTrue(form.error.isVisible())
            with patch.object(QFileDialog, "getExistingDirectory", return_value=str(folder)):
                form.browse.click()
            form.name.setText("新别名")
            form.confirm.click()
            self.assertEqual((folder / "keep").read_text(), "original")
            self.assertEqual(settings.load()["project_names"][str(folder)], "新别名")
            self.assertFalse((self.root / "新别名").exists())
            win.add_workdir_btn.click()
            form = win.overlay.findChild(NameForm)
            form.name.setText("不要新建")
            QTest.keyClick(form.name, Qt.Key_Escape)
            self.assertFalse((self.root / "不要新建").exists())
            self.assertFalse(win.overlay.isVisible())

    def test_grouping_mode_and_folds(self):
        win = self.win
        a = self.root / "A"
        b = self.root / "B"
        a.mkdir()
        b.mkdir()
        win._new_session()
        chat = win.session["id"]
        self.assertTrue(win.chat_mode_btn.isChecked())
        win._new_session(directory=str(b))
        other = win.session["id"]
        win._new_session()
        win.input.setPlainText("draft")
        with patch.object(QMenu, "exec_", lambda menu, pos: menu.actions()[-2]), \
                patch.object(QFileDialog, "getExistingDirectory", return_value=str(a)):
            win.project_btn.click()
        sid = win.session["id"]
        self.assertEqual(win.input.toPlainText(), "draft")
        self.app.processEvents()
        groups = win.session_list.groups
        self.assertEqual(groups[str(a)][-1][0].data(Qt.UserRole), sid)
        self.assertEqual(groups[str(b)][-1][0].data(Qt.UserRole), other)
        button = groups[str(a)][0]
        QTest.mouseClick(button, Qt.LeftButton)
        self.assertTrue(groups[str(a)][-1][0].isHidden())
        self.assertFalse(groups[str(b)][-1][0].isHidden())
        self.assertEqual(win.session["id"], sid)
        self.assertIn(str(a), settings.load()["collapsed_projects"])
        QTest.mouseClick(button, Qt.LeftButton)
        self.assertFalse(groups[str(a)][-1][0].isHidden())
        win.chat_mode_btn.click()
        self.assertEqual(sessions.workdir(sessions.load(sid)), "")
        self.assertEqual(len(win.session_list.groups[str(a)][-1]), 0)
        self.assertTrue(win.perm_btn.isHidden())
        win.work_mode_btn.click()
        self.assertEqual(sessions.workdir(sessions.load(sid)), str(a))
        win._reload_session_list(other)
        self.assertEqual(win.project_btn.toolTip(), str(b))
        win._reload_session_list(chat)
        self.assertTrue(win.chat_mode_btn.isChecked())

    def test_session_menu_targets_clicked_session(self):
        win = self.win
        win._new_session(directory=str(self.root))
        sid = win.session["id"]
        win.session["messages"] = [{"role":"user","content":"question"},{"role":"assistant","content":"answer"}]
        sessions.save(win.session)
        win._new_session()
        active = win.session["id"]

        def pick(label):
            self.app.processEvents()
            row = win.session_list.groups[str(self.root)][-1][0]
            def choose(menu, pos):
                actions = menu.actions()
                self.assertNotIn("归档", [a.text() for a in actions])
                choices = actions + actions[2].menu().actions()
                return next(a for a in choices if a.text() == label)
            with patch.object(QMenu, "exec_", choose):
                win._session_menu(win.session_list.visualItemRect(row).center())
        pick("置顶")
        self.assertTrue(sessions.load(sid)["pinned"])
        pick("取消置顶")
        self.assertFalse(sessions.load(sid)["pinned"])
        pick("重命名")
        form = win.overlay.findChild(NameForm)
        form.name.setText("订单修复")
        form.confirm.click()
        self.assertEqual(sessions.load(sid)["title"], "订单修复")
        pick("复制工作目录")
        self.assertEqual(self.app.clipboard().text(), str(self.root))
        pick("复制聊天内容")
        self.assertEqual(self.app.clipboard().text(), "我：question\n\nAgent：answer")
        self.assertEqual(win.session["id"], active)

    def test_chat_ignores_tool_requests_and_old_work_results(self):
        legacy = {"messages": []}
        worker = AgentWorker(None, legacy, "", "", "", "", str(self.root), True)
        self.assertIsNone(worker.root)
        history = [{"role":"user","content":"old"},
                   {"role":"assistant","content":None,"tool_calls":[{"id":"call"}]},
                   {"role":"tool","content":"private-output","tool_call_id":"call"}]
        with patch("app.agent.ToolRunner") as runner:
            chat = Agent(None, "gpt-5-mini", "api_key")
            self.assertFalse(chat.tools)
            with patch.object(chat, "_stream", return_value=[
                    dict(type="tool_calls", calls=[dict(function=dict(name="list_dir"))])]) as stream:
                result = list(chat.run(history, "hello"))
            request = json.dumps(stream.call_args.args[0])
            self.assertNotIn("private-output", request)
            self.assertNotIn("tool_calls", request)
            self.assertEqual(result[-1]["type"], "error")
            self.assertFalse(chat._execute("read_file", {"path":"a"})[1])
            runner.assert_not_called()

    def test_worker_scope_and_unavailable_directory(self):
        win = self.win
        win._set_context(str(self.root))
        win.api.preflight.return_value = {"route":"api_key"}
        win.input.setPlainText("hello")
        with patch.object(AgentWorker, "start"):
            win._send()
            self.assertEqual(win.worker.root, str(self.root))
            self.assertFalse(win.chat_mode_btn.isEnabled())
            win.worker = None
            win._set_busy(False)
            win.session["working_dir"] = str(self.root / "missing")
            win.input.setPlainText("keep")
            win._send()
            self.assertIsNone(win.worker)
            self.assertEqual(win.input.toPlainText(), "keep")
            win.chat_mode_btn.click()
            win._send()
            self.assertIsNone(win.worker.root)
            win.worker = None

