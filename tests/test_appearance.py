"""外观设置的独立缩放、持久化和即时生效回归。"""  # 检查缩放、保存和界面即时更新
import os  # 访问系统环境和路径
import sys  # 访问 Python 的运行参数和模块路径
import tempfile  # 把测试文件放在临时目录
import unittest  # 使用标准库的测试用例和断言
from pathlib import Path  # 用路径对象定位文件
from unittest.mock import Mock, patch  # 模拟外部依赖并记录调用
os.environ['QT_QPA_PLATFORM'] = 'offscreen'  # 无需在桌面上弹出测试窗口
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'client'))  # 从仓库加载客户端代码
from PyQt5.QtTest import QTest  # 模拟用户操作并等待界面响应
from PyQt5.QtWidgets import QApplication, QComboBox  # 准备这个窗口需要的
with tempfile.TemporaryDirectory() as folder, patch('app.paths.data_dir', return_value=Path(folder)):  # 加载窗口模块时把数据目录指向临时位置
    from app import settings  # 使用客户端的设置读写逻辑
    from app.ui.settings_dialog import SettingsPanel  # 使用实际的设置面板
    from app.ui.main_window import ChatView, MainWindow  # 同时测试聊天区和主窗口
    from app.ui.styles import scale_css  # 用实际的样式缩放函数


class AppearanceTests(unittest.TestCase):  # 集中检查桌面端的外观表现
    @classmethod  # 让测试类统一管理共用资源
    def setUpClass(cls):  # 同一组测试只初始化一次
        cls.app = QApplication.instance() or QApplication([])  # 复用已有的 Qt 应用，避免重复创建
        cls.app.setQuitOnLastWindowClosed(False)  # 关闭最后一个窗口后仍保留测试进程

    def test_model_brand_icons(self):  # 验证每家模型服务商都有可用图标
        from app.ui.main_window import _provider_pixmap, PROVIDER_ICONS, MODEL_CATALOG  # 取出图标加载函数和模型清单
        from app.paths import asset  # 按客户端规则查找图片文件
        from PyQt5.QtGui import QPixmap  # 让 Qt 实际解码图标
        self.assertEqual({m["provider"] for m in MODEL_CATALOG}, set(PROVIDER_ICONS))  # 清单里的服务商和图标映射应该一一对应
        for filename in [*PROVIDER_ICONS.values(), "openai-dark.png"]:  # 连深色主题的专用图标一起检查
            self.assertFalse(QPixmap(str(asset("img/" + filename))).isNull())  # 确保图片能正常载入
        for size in (18, 22):  # 覆盖两种常用图标尺寸
            icons = [_provider_pixmap(provider, size) for provider in PROVIDER_ICONS]  # 按同一尺寸生成各家图标
            for icon in icons:  # 逐个核对渲染结果
                self.assertEqual(icon.width() / icon.devicePixelRatio(), size)  # 扣除高分屏倍率后尺寸应符合要求
                self.assertTrue(icon.hasAlphaChannel())  # 图标应支持透明背景
            self.assertNotEqual(_provider_pixmap("openai", size, "light").toImage(),  # 取浅色主题下的 OpenAI 图标
                                _provider_pixmap("openai", size, "dark").toImage())  # 确认深色主题使用了不同图片

    def test_invalid_scales_and_integer_qss(self):  # 检查异常缩放值和样式像素取整
        for value in (None, 'bad', float('nan'), float('inf')):  # 覆盖空值、文本和非有限数字
            self.assertEqual(settings.font_scale({'font_scale': value}), 1.0)  # 字号应回到默认倍率
            self.assertEqual(settings.ui_scale({'ui_scale': value}), 1.0)  # 界面尺寸同样恢复默认
            self.assertEqual(settings.chat_scale({'chat_scale': value}), 1.0)  # 聊天字号也要回到默认
        self.assertEqual(scale_css('font-size: 13.5px;', 1.5), 'font-size:20px;')  # 缩放后的字号应取整到 20 像素
        self.assertEqual(settings.ui_scale({'ui_scale': 9}), 1.25)  # 界面缩放过大时应限制到上限

    def test_message_bubbles_fit_content_during_resize(self):  # 检查窗口大小变化时气泡能否贴合内容
        chat = ChatView('light')  # 新建浅色聊天视图
        self.addCleanup(chat.close)  # 测试结束时自动关掉视图
        chat.resize(900, 500)  # 先提供较宽的聊天区域
        chat.show()  # 显示后让 Qt 计算布局
        chat.add_user('hello')  # 添加一条英文短消息
        chat.add_user('一段中文和很长的路径 ' + 'abc' * 90)  # 再加一条有长字符串的中文消息
        for width, scale in [(900, 1), (375, 1.6), (820, 0.8)]:  # 分别模拟宽屏、窄屏和不同缩放倍率
            chat.set_scale(scale)  # 应用当前的文字倍率
            chat.resize(width, 500)  # 调整宽度，保持高度不变
            self.app.processEvents()  # 处理排队的界面事件
            short, long = chat._user_tables()  # 找到短消息和长消息对应的气泡
            layout = chat.document().documentLayout()  # 获取 Qt 实际排版结果
            short_width = layout.frameBoundingRect(short).width() - short.format().leftMargin()  # 扣掉左侧留白得到短气泡宽度
            long_width = layout.frameBoundingRect(long).width() - long.format().leftMargin()  # 同样算出长气泡的实际宽度
            line = short.firstCursorPosition().block().layout().lineAt(0)  # 找到短消息排版后的首行
            self.assertAlmostEqual(short_width, line.naturalTextWidth() + 2 * chat.BUBBLE_X, delta=2)  # 短气泡应只占文字和左右内边距的宽度
            self.assertLess(short_width, long_width)  # 短消息不应被拉到和长消息一样宽
            self.assertLessEqual(long_width, chat.viewport().width() * 0.76)  # 长气泡最多占可见区域宽度的 76%
            self.assertEqual(chat.horizontalScrollBar().maximum(), 0)  # 气泡不应把横向滚动条撑出来
            self.assertIn('hello', chat.toPlainText())  # 调整尺寸后原消息仍在

    def test_save_independent_scales_and_reset_without_writing(self):  # 检查三种缩放能独立保存，重置时先不写盘
        with patch('app.settings.load', return_value=dict(settings.DEFAULTS)), patch('app.keystore.load_keys', return_value={}), patch('app.settings.save') as save, patch('app.keystore.save_keys'):  # 使用默认设置，拦截配置和密钥读写
            panel = SettingsPanel()  # 创建设置面板
            panel.font_spin.setValue(120)  # 把普通字体调至 120%
            panel.chat_spin.setValue(140)  # 把聊天字体调至 140%
            panel.ui_spin.setValue(90)  # 把界面控件调至 90%
            panel._save()  # 模拟点击保存
            data = save.call_args.args[0]  # 取出交给保存函数的内容
            self.assertEqual((data['font_scale'], data['chat_scale'], data['ui_scale']), (1.2, 1.4, 0.9))  # 检查百分比已分别转成正确倍率
            save.reset_mock()  # 清掉之前那次保存记录
            panel._reset_sizes()  # 模拟点击恢复默认尺寸
            self.assertEqual(panel.font_spin.value(), 100)  # 字号控件应回到 100%
            save.assert_not_called()  # 按下重置时不应自动保存
            panel.deleteLater()  # 让 Qt 在事件循环中释放面板

    def test_same_theme_applies_font_immediately_and_settings_scrolls(self):  # 检查主题不变时字体是否立即更新，设置页能否放下
        data = dict(settings.DEFAULTS, theme='light')  # 用浅色主题启动这个测试窗口
        with patch('app.settings.load', side_effect=lambda: dict(data)), patch('app.settings.save'), patch('app.keystore.load_keys', return_value={}), patch('app.keystore.get_key', return_value=''), patch('app.sessions.list_sessions', return_value=[]):  # 隔离本地设置、密钥和历史会话
            win = MainWindow(Mock(), {}, dict(data))  # 用模拟接口打开真实主窗口
            win.resize(1000, 700)  # 固定测试窗口的初始大小
            win.show()  # 显示窗口，让布局生效
            self.app.processEvents()  # 处理排队的界面事件
            before = win.top_title.font().pixelSize()  # 记下调整前的标题字号
            data.update(font_scale=1.5, chat_scale=1.6, ui_scale=1.25)  # 只改三种缩放倍率
            win._apply_settings()  # 模拟用户应用新设置
            self.app.processEvents()  # 处理排队的界面事件
            self.assertGreater(win.top_title.font().pixelSize(), before)  # 标题字体应该立刻变大
            self.assertEqual(win.chat.scale, 1.6)  # 聊天区独立使用 1.6 倍
            self.assertEqual(win.input.height(), 132)  # 输入框也应随界面缩放
            for button in (win.attach_btn, win.send_btn, win.stop_btn):  # 逐个检查输入区按钮的尺寸和显示效果
                self.assertEqual(button.width(), button.height())  # 按钮应当保持正方形
                self.assertTrue(button.accessibleName())  # 每个按钮都要有可供读屏的名称
            # 等缩放引起的嵌套布局调整完成，再比较两个操作的位置。
            QTest.qWait(50)  # 等待布局稳定
            send_position = win.send_btn.geometry()  # 记下发送按钮的位置和大小
            win._set_busy(True)  # 模拟开始生成回复
            QTest.qWait(50)  # 等待界面切换完成
            self.assertTrue(win.send_btn.isHidden())  # 发送按钮此时应隐藏
            self.assertEqual(win.stop_btn.geometry(), send_position)  # 停止按钮应恰好替换发送按钮
            win._set_busy(False)  # 模拟回复完成
            self.assertTrue(win.stop_btn.isHidden())  # 此时停止按钮应隐藏
            self.assertTrue(win.send_btn.isVisible())  # 发送按钮应重新出现
            win._open_settings()  # 打开主窗口里的设置面板
            self.app.processEvents()  # 处理排队的界面事件
            panel = win.settings_panel  # 取得窗口里已经打开的设置页
            self.assertFalse(win.overlay.isVisible())  # 打开设置时不需要额外遮罩
            self.assertFalse(panel.findChildren(QComboBox))  # 设置页不应出现下拉框
            for section, scroll in panel.pages.items():  # 每个设置栏目都要能在小窗口里滚动查看
                panel.select(section)  # 切到待检查的栏目再测量可见范围
                QTest.qWait(25)  # 给后台操作和窗口事件留出处理时间
                self.assertEqual(scroll.horizontalScrollBar().maximum(), 0, section)  # 逐页检查内容是否能在窗口宽度内放下
            panel.back.click()  # 模拟用户点击返回按钮
            self.assertTrue(win.splitter.isVisible())  # 返回后重新显示主界面
            win.close()  # 关闭测试窗口


if __name__ == '__main__':  # 仅在直接运行脚本时执行
    unittest.main()  # 发现并运行本文件的测试
