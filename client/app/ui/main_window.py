"""主工作台：组织会话列表、聊天渲染、模型选择和文件操作确认；耗时任务交给 AgentWorker。"""  # 把历史会话、当前聊天和工具操作集中在主窗口

import html  # 转义消息里的 HTML 特殊字符
import re  # 匹配消息里的 Markdown 标记
import threading  # 定期在后台检查登录和授权状态
from datetime import datetime  # 计算对话记录和今天相差几天
from pathlib import Path

from PyQt5.QtCore import QPoint, QRectF, QSize, Qt, QTimer, QUrl, pyqtSignal  # 使用 Qt 的坐标、定时器、链接和信号
from PyQt5.QtGui import (QColor, QDesktopServices, QFont, QIcon,  # 加载颜色、字体、图标和系统链接工具
                         QPainter, QPen, QPixmap, QTextDocument)
from PyQt5.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame,  # 引入应用、下拉框、目录选择器和面板
                             QGraphicsDropShadowEffect, QHBoxLayout, QLabel,  # 准备阴影、横向布局和文字控件
                             QMainWindow, QPlainTextEdit, QPushButton, QSplitter,
                             QStackedLayout, QTextBrowser, QVBoxLayout, QWidget)

from ..i18n import english, set_language, tr
from .language import bind_shell, language_buttons
from .. import keystore, registry_store, sessions, settings  # 读写密钥、登录信息、会话和用户偏好
from ..paths import ICON_PATH, asset, talk_dir  # 定位图标、其他资源和对话文件
from ..providers import MODEL_CATALOG, PROVIDER_LABELS, provider_of, apply_catalog, canonical_model  # 查找模型所属厂商并同步可用清单
from ..version import APP_VERSION  # 显示当前程序版本
from ..workers import AgentWorker  # 把模型调用和工具操作放到后台
from .attachments import AttachmentBar, MessageInput, image_from_url
from .settings_dialog import SettingsPanel, masked_card_tail
from .sidebar_icons import sidebar_pixmap
from .styles import palette, stylesheet
from .workspace import ElidedLabel, NameForm, RoundedMenu, SessionList, chat_title, project_name, project_paths


# ---------------------------------------------------------------------------
PROVIDER_ICONS = {  # 按服务商标识查找图标文件
    "deepseek": "deepseek-color.png",  # DeepSeek 使用彩色图标
    "openai": "openai.png",  # OpenAI 默认用浅色主题图标
    "gemini": "gemini-color.png",  # Gemini 使用彩色图标
    "glm": "zhipu-color.png",  # GLM 对应智谱的图标
}  # 其余厂商会用下面的文字代替图片


def _provider_pixmap(provider: str, size: int = 22, theme: str = "light") -> QPixmap:  # 按主题和显示尺寸生成模型图标
    # 资源随应用安装，按双倍分辨率缩放，避免高 DPI 屏幕上的锯齿。
    filename = PROVIDER_ICONS.get(provider)  # 先查看这家厂商有没有自带图片
    if provider == "openai" and theme == "dark":  # 深色背景下单独处理 OpenAI
        filename = "openai-dark.png"  # 换成深色主题专用图片
    source = QPixmap(str(asset(f"img/{filename}"))) if filename else QPixmap()  # 从资源目录读图，找不到配置先用空图
    if not source.isNull():  # 图片可以正常读取时
        pixmap = source.scaled(size * 2, size * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)  # 按两倍尺寸等比例缩放，保留高清细节
    else:  # 缺少图片或解码失败时
        pixmap = QPixmap(size * 2, size * 2)  # 同样准备两倍分辨率的画布
        pixmap.fill(Qt.transparent)  # 让文字背后透出当前背景
        painter = QPainter(pixmap)  # 准备在空图上画字
        painter.setPen(QColor(palette(theme)["text"]))  # 使用主题里的正文颜色
        painter.drawText(pixmap.rect(), Qt.AlignCenter, provider[:1].upper() or "?")  # 居中显示厂商首字母，名称为空则显示问号
        painter.end()  # 完成替代图标绘制
    pixmap.setDevicePixelRatio(2)  # 告诉 Qt 实际显示边长是图片的一半
    return pixmap  # 把图标交给模型列表


class ModelRow(QFrame):  # 模型菜单里可以点击的一行
    clicked = pyqtSignal(str)  # 点击后把模型标识交给菜单

    def __init__(self, model_id: str, label: str, provider: str,  # 接收模型标识、名称和厂商
                 meta: str, badge: str, badge_color: str,  # 再传入说明、角标和角标颜色
                 selected: bool, enabled: bool, theme: str = "light"):  # 确定是否选中、能否使用以及当前主题
        super().__init__()  # 初始化这一行的外框
        self.model_id = model_id  # 记住点击时要传出的模型标识
        self.enabled = enabled  # 记录这行是否响应选择
        self.setObjectName("ModelRowSelected" if selected else "ModelRow")  # 已选模型使用高亮背景
        self.setCursor(Qt.PointingHandCursor if enabled else Qt.ForbiddenCursor)  # 可用时显示手形，不可用时显示禁止符号
        layout = QHBoxLayout(self)  # 让图标、名称和说明并排排列
        layout.setContentsMargins(12, 7, 12, 7)  # 给行内文字留出四周空白
        layout.setSpacing(10)  # 分隔图标和各段文字

        icon = QLabel()  # 准备用来放厂商图标的标签
        icon.setPixmap(_provider_pixmap(provider, theme=theme))  # 按当前主题取图标
        icon.setFixedSize(22, 22)  # 保证每一行图标尺寸一致
        icon.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # 点击图标时让整行收到事件
        name = QLabel(label)  # 显示模型名称
        name.setObjectName("ModelName")  # 套用模型名的字号
        name.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # 点击名字也视作点击整行
        layout.addWidget(icon)  # 先放厂商图标
        layout.addWidget(name)  # 名字紧跟在图标后面
        if badge:  # 有额外标记才显示角标
            tag = QLabel(badge)  # 把标记文字装进小标签
            tag.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # 避免角标挡住点击操作
            tag.setStyleSheet(  # 单独给这枚角标设样式
                f"color:{badge_color};border:1px solid {badge_color};"  # 文字和边框共用指定颜色
                "border-radius:9px;padding:1px 8px;font-size:10.5px;"  # 用小字号、圆角和留白区分标签
                "background:transparent;")  # 保留底下的整行背景
            layout.addWidget(tag)  # 角标紧跟模型名称
        layout.addStretch(1)  # 把后面的说明推到右侧
        meta_label = QLabel(meta)  # 显示模型附加信息
        meta_label.setObjectName("ModelMeta")  # 用次要字色显示说明
        meta_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # 让鼠标事件传到外框
        layout.addWidget(meta_label)  # 将附加信息放到行尾
        check = QLabel("✓" if selected else "")  # 仅给当前选中的模型打勾
        check.setStyleSheet("color:#0f766e;font-weight:700;font-size:15px;")  # 用醒目的绿色粗体绘制勾号
        check.setFixedWidth(16)  # 其他行也留出同样的空间，保持对齐
        check.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # 点击勾号时仍然选中整行
        layout.addWidget(check)  # 勾号排在最右侧
        if not enabled:  # 如果这个模型暂时不能选
            self.setToolTip(tr("请先在「模型与密钥」中填写该厂商 API Key"))

    def mouseReleaseEvent(self, event):  # 处理用户松开鼠标的动作
        if self.enabled and event.button() == Qt.LeftButton:  # 只有可用行的左键操作才算选择
            self.clicked.emit(self.model_id)  # 发送该行对应的模型标识
        super().mouseReleaseEvent(event)  # 交给 Qt 继续处理正常的鼠标事件


class UpComboBox(QComboBox):  # 调整模型下拉列表的弹出方向
    """下拉列表优先向上弹出，避免在窗口底部溢出。"""  # 按钮靠近窗口底部时优先利用上方空间

    def showPopup(self):  # 打开列表后重新安排位置
        super().showPopup()  # 让 Qt 先生成正常的下拉列表
        popup = self.view().window()  # 取到列表实际所在的弹出窗口
        QTimer.singleShot(0, lambda: self._move_popup(popup))  # 等本轮布局结束再按真实高度定位

    def _move_popup(self, popup):  # 根据按钮所在屏幕选定弹出方向
        top = self.mapToGlobal(QPoint(0, 0))  # 把按钮左上角换成屏幕坐标
        screen = QApplication.screenAt(top) or QApplication.primaryScreen()  # 优先使用按钮所在的显示器
        height = popup.height()  # 读出弹出列表实际高度
        y = top.y() - height - 2  # 默认在按钮上面留两像素空隙
        if screen:  # 找得到显示器时检查边界
            area = screen.availableGeometry()  # 排除任务栏占用的区域
            if y < area.top():  # 列表向上会超出可用区域时
                y = top.y() + self.height() + 2  # 改在按钮下方打开
        else:  # 上方空间足够时
            y = top.y() - height - 2  # 保持在按钮上方并稍微留缝
        popup.move(top.x(), y)  # 让列表与按钮左侧对齐


class ClickCatcher(QWidget):  # 接收菜单之外的空白处点击
    """用户菜单打开时铺满窗口，点击空白处关闭菜单。"""  # 铺满主窗口，方便用户点别处收起菜单

    clicked = pyqtSignal()  # 通知菜单外面发生了点击

    def mousePressEvent(self, event):  # 鼠标按下时立即响应
        self.clicked.emit()  # 通知外层可以关闭菜单
        super().mousePressEvent(event)  # 保留 Qt 的默认处理


class Overlay(QWidget):  # 用同一个遮罩显示提示或设置内容
    """应用内遮罩层：不弹独立窗口，打开时阻塞其他界面操作。"""  # 遮罩拦住底层窗口，避免用户误点

    def __init__(self, parent):  # 接收需要被盖住的父控件
        super().__init__(parent)  # 让遮罩跟随父控件的生命周期
        self.setObjectName("Overlay")  # 应用半透明背景样式
        self.setAttribute(Qt.WA_StyledBackground, True)  # 允许 Qt 绘制样式表里的背景
        self.hide()  # 平时不挡住工作区
        self._layout = QVBoxLayout(self)  # 从上到下安排弹层的位置
        self._layout.setContentsMargins(24, 24, 24, 24)  # 四边至少预留一圈空白
        self._layout.addStretch(1)  # 顶部放可伸缩的空白
        row = QHBoxLayout()  # 中间一行用来水平居中
        row.addStretch(1)  # 先在卡片左侧留出弹性空间
        self.card = QFrame()  # 创建承载内容的卡片
        self.card.setObjectName("OverlayCard")  # 应用卡片背景和圆角
        self.card_layout = QVBoxLayout(self.card)  # 在卡片内纵向排列内容
        self.card_layout.setContentsMargins(20, 20, 20, 16)  # 文字和按钮与卡片边缘保持距离
        self.card_layout.setSpacing(12)  # 分隔标题、正文和操作区
        row.addWidget(self.card)  # 把弹层卡片放进中间一行
        row.addStretch(1)  # 右侧与左侧对称留白
        self._layout.addLayout(row)  # 将居中的卡片行放进遮罩
        self._layout.addStretch(1)  # 底部对称留白，让卡片垂直居中

    def _clear(self):  # 清空上一次打开的弹层及其按钮
        # 按钮行属于嵌套布局；只删顶层 widget 会留下“知道了”等旧按钮。
        def clear_layout(layout):  # 一层层拆掉嵌套布局里的内容
            while layout.count():  # 布局里还有东西时继续
                item = layout.takeAt(0)  # 取出当前排在最前面的项
                child = item.layout()  # 检查这个位置是不是套了一层布局
                if child is not None:  # 如果还有子布局
                    clear_layout(child)  # 先清掉子布局内的所有项
                    child.deleteLater()  # 再让 Qt 稍后释放空布局
                widget = item.widget()  # 查看当前项有没有实际控件
                if widget is not None:  # 找到控件时也要从界面移走
                    # deleteLater 在下一轮事件循环才释放，先隐藏并脱离父级。
                    widget.hide()  # 立刻隐藏，防止旧按钮仍然可见
                    widget.setParent(None)  # 解除父子关系，让卡片不再找到它
                    widget.deleteLater()  # 等事件循环空闲时再释放控件

        clear_layout(self.card_layout)  # 从卡片最外层布局开始清理

    def open_form(self, form):
        self._clear()
        self._content_mode = "form"
        self._fit_card()
        self.card_layout.addWidget(form)
        form.cancelled.connect(self.close_overlay)
        self._show()
        form.name.setFocus()
        form.name.selectAll()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self._content_mode == "form":
            self.close_overlay()
        else:
            super().keyPressEvent(event)

    def open_message(self, title: str, body: str, buttons: list | None = None,  # 在主窗口里弹出一条带操作按钮的消息
                     kind: str = "info"):  # 默认按普通提示处理
        self._clear()  # 移除上一次弹层的全部内容
        title, body = tr(title), tr(body)
        self._content_mode = 'message'  # 消息框使用较紧凑的尺寸
        self._fit_card()  # 按当前窗口大小调整卡片
        title_label = QLabel(title)  # 显示本次提示的标题
        title_label.setObjectName("OverlayTitle")  # 使用弹层标题样式
        title_label.setWordWrap(True)  # 长标题放不下时允许折行
        self.card_layout.addWidget(title_label)  # 把标题放在卡片最上面
        body_label = QLabel(body)  # 准备显示正文
        body_label.setTextFormat(Qt.PlainText)  # 按纯文本处理，避免把内容当成标签
        body_label.setObjectName("OverlayBody")  # 应用说明文字的样式
        body_label.setWordWrap(True)  # 让长句自动换行
        if kind == "error":  # 错误类消息要显眼一些
            body_label.setStyleSheet("color:#c2413b;")  # 把正文标签改成红色
        if len(body) > 260 or body.count("\n") > 7:  # 文字过多或行数过多时改用滚动预览
            preview = QPlainTextEdit(body)  # 用纯文本框承载长内容
            preview.setReadOnly(True)  # 只允许查看和复制
            preview.setMaximumHeight(240)  # 限制高度，给操作按钮留空间
            self.card_layout.addWidget(preview)  # 在卡片里放入长文本预览
        else:  # 短消息直接使用普通标签
            self.card_layout.addWidget(body_label)  # 把正文放在标题下方
        row = QHBoxLayout()  # 创建底部按钮行
        row.addStretch(1)  # 把按钮推到右侧
        for text, callback, primary in (buttons or [(tr("知道了"), None, True)]):
            button = QPushButton(tr(text))
            button.setObjectName("Primary" if primary else "Ghost")  # 主次操作使用不同样式
            button.setMinimumWidth(96)  # 给较短的文字也留足点击区域
            if callback is None:  # 该按钮没有附加动作时
                button.clicked.connect(self.close_overlay)  # 点击只关闭当前弹层
            else:  # 如果还有需要执行的操作
                def handler(_checked=False, cb=callback):  # 用默认参数记住本轮对应的回调
                    self.close_overlay()  # 先关掉消息框，为下一步腾位置
                    cb()  # 再执行用户选中的操作
                button.clicked.connect(handler)  # 把这个处理函数连到当前按钮
            row.addWidget(button)  # 按传入顺序排好操作按钮
        self.card_layout.addLayout(row)  # 把按钮放到消息正文下面
        self._show()  # 显示组装好的提示框

    def _fit_card(self):  # 根据内容类型和窗口大小调整卡片
        parent = self.parentWidget()  # 读取遮罩所在的父控件
        if parent is None:  # 已经没有父控件时
            return  # 暂时无法计算边界
        self.card.setFixedWidth(max(240, min(520, parent.width() - 48)))
        self.card.setMinimumHeight(0)  # 清除上一次固定高度留下的限制
        self.card.setMaximumHeight(max(120, parent.height() - 48))  # 给顶部和底部留出空间

    def _show(self):  # 让弹层盖住整个工作区
        parent = self.parentWidget()  # 找到需要遮住的控件
        if parent:  # 确认父控件仍在
            self.setGeometry(parent.rect())  # 按父控件内部的完整范围定位
        self.show()  # 显示遮罩和卡片
        self.raise_()  # 将遮罩移到其他内容上面

    def close_overlay(self):  # 关闭并清理本次弹层
        self.hide()  # 先让下方界面恢复可见
        self._clear()  # 再移除弹层里的内容

    def resizeEvent(self, event):  # 窗口大小改变时让弹层同步调整
        parent = self.parentWidget()  # 重新读取当前父控件
        if parent:  # 父控件存在才重新定位
            self.setGeometry(parent.rect())  # 让遮罩继续铺满可用区域
        self._fit_card()  # 重新计算中间卡片尺寸
        super().resizeEvent(event)  # 交回 Qt 完成默认的尺寸调整


# ---------------------------------------------------------------------------
def _relative_date(text: str) -> str:  # 把会话时间缩短成侧栏里好读的日期
    try:  # 尝试按会话记录的格式读取时间
        stamp = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")  # 解析保存的年月日和时分秒
    except (TypeError, ValueError):  # 时间缺失或格式不匹配时
        return ""  # 不在界面上展示无效日期
    delta = (datetime.now().date() - stamp.date()).days  # 只按日历日期相减，忽略时分秒
    if delta <= 0:  # 当天或晚于本机日期时
        return tr("今天")
    if delta == 1:
        return tr("昨天")
    if delta < 7:
        return f"{delta} days ago" if english() else f"{delta}天前"
    return stamp.strftime("%m-%d")  # 更早的会话只显示月和日


class ClickableFrame(QFrame):  # 让普通面板也能像按钮一样响应点击
    clicked = pyqtSignal()  # 点击时通知外部控件

    def mouseReleaseEvent(self, event):  # 鼠标松开时判断是否触发点击
        if event.button() == Qt.LeftButton:  # 只响应左键
            self.clicked.emit()  # 向外发送点击通知
        super().mouseReleaseEvent(event)  # 保留原有的控件行为


class ComposerButton(QPushButton):  # 输入区内用图形表示操作的按钮
    """直接绘制工具栏图标，避免不同字体的箭头和加号偏离圆心。"""  # 直接画图形，换字体时图标仍然居中

    def __init__(self, action, label):  # 分别传入操作标识和给用户看的名称
        super().__init__()  # 先初始化按钮本身
        self.setObjectName(action)  # 操作标识决定样式和绘制的图形
        self.setAccessibleName(label)  # 给读屏软件提供文字名称
        self.setToolTip(label)  # 鼠标停留时也显示操作说明
        self.setCursor(Qt.PointingHandCursor)  # 提示用户这里可以点击

    def paintEvent(self, event):  # 在按钮上绘制发送、停止或加号图形
        super().paintEvent(event)  # 先让 Qt 画好主题背景和边框
        painter = QPainter(self)  # 准备在按钮表面继续画图
        painter.setRenderHint(QPainter.Antialiasing)  # 平滑图形边缘
        painter.setWindow(-20, -20, 40, 40)  # 把绘图原点放在按钮正中心
        color = self.palette().buttonText().color()  # 跟随当前按钮状态选择图标颜色
        painter.setPen(QPen(color, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))  # 用圆头实线绘制，转角也保持圆润
        if self.objectName() == "Send":  # 发送键使用朝上的箭头
            painter.drawLine(0, -8, 0, 8)  # 画箭头中间的竖线
            painter.drawLine(-7, -1, 0, -8)  # 补上箭头左半边
            painter.drawLine(0, -8, 7, -1)  # 补上箭头右半边
        elif self.objectName() == "Stop":  # 停止键显示实心方块
            painter.setPen(Qt.NoPen)  # 去掉方块轮廓线
            painter.setBrush(color)  # 用当前文字色填充
            painter.drawRoundedRect(QRectF(-6, -6, 12, 12), 2, 2)  # 在中心画一个小圆角方块
        else:  # 其他操作按钮使用加号
            painter.drawLine(-7, 0, 7, 0)  # 画加号的横线
            painter.drawLine(0, -7, 0, 7)  # 画穿过中心的竖线


def _user_caption(text, attachments):
    labels = {"folder": tr("文件夹"), "file": tr("文件"), "image": tr("图片")}
    names = [f"[{labels[item['kind']]}] {item['name']}" for item in attachments]
    return "\n".join(filter(None, [text, *names]))


class ChatView(QTextBrowser):  # 在富文本区域里显示聊天消息和工具结果
    BUBBLE_X = 16  # 用户气泡左右各留的空白
    BUBBLE_Y = 9  # 用户气泡上下各留的空白

    def __init__(self, theme: str, scale: float = 1.0, parent=None):  # 创建带独立主题和字号的聊天区
        super().__init__(parent)  # 把聊天区放进指定父控件
        self.setObjectName("Chat")  # 使用聊天区的背景和留白样式
        self.setOpenLinks(False)
        self.anchorClicked.connect(self._copy_image)
        self.images = {}
        self.work_mode = False
        self.theme = theme  # 记住当前使用的配色主题
        self.scale = max(0.7, min(2.0, scale))  # 把聊天文字缩放限制在 70% 到 200%
        self.blocks = []  # 按顺序保存需要显示的消息块
        self._assistant = None  # 当前没有正在接收的助手回复
        self._apply_default_font()  # 先设置富文本缺少字号时用的字体
        self.render()  # 绘制初始聊天内容

    def _apply_default_font(self):  # 给控件和富文本文档设置统一的默认字体
        """兜底字号。

        Qt 的富文本引擎对 <body style="font-size:..."> 的继承支持不稳定，
        样式失效时会回落到 QTextBrowser 的默认小字号，所以这里用
        setDefaultFont 再兜一层，保证聊天区文字不会变小。
        """  # 下面分别设置控件与文档的默认值
        font = QFont("Microsoft YaHei UI", max(9, int(13 * self.scale)))  # 使用微软雅黑并限制最小字号
        self.setFont(font)  # 让聊天控件本身采用这个字体
        self.setStyleSheet(f"font-size:{round(16 * self.scale)}px;")  # 按当前缩放比例设置像素字号
        self.document().setDefaultFont(font)  # 富文本中没指定字体的部分也能跟着缩放

    def _fs(self, base: float) -> str:  # 换算聊天内容里某种文字的实际大小
        """把基准字号按当前缩放换算成 CSS 像素值。"""  # 结果可直接填到富文本样式里
        return f"{round(base * self.scale)}px"  # 缩放后取整，再补上像素单位

    def set_theme(self, theme: str):  # 切换聊天区的配色
        self.theme = theme  # 保存新的主题选择
        self.render()  # 用新颜色重新绘制已有消息

    def set_scale(self, scale: float):  # 单独调整聊天区字号
        self.scale = max(0.7, min(2.0, scale))  # 避免缩得太小或放得太大
        self._apply_default_font()  # 同步更新文档的默认字号
        self.render()  # 让已有消息也用新倍率重新排版

    def wheelEvent(self, event):  # 处理聊天区的鼠标滚轮操作
        """Ctrl + 滚轮缩放聊天区字号（0.7x ~ 2.0x）。"""  # 按住 Ctrl 时滚轮改为调节字号
        if event.modifiers() & Qt.ControlModifier:  # 检查用户是否按着 Ctrl
            step = 0.05 if event.angleDelta().y() > 0 else -0.05  # 向上放大，向下缩小，每次五个百分点
            self.set_scale(self.scale + step)  # 交给统一的缩放方法限制范围
            event.accept()  # 标记这次滚轮操作已处理
            return  # 改变字号时不再同时滚动页面
        super().wheelEvent(event)  # 普通滚轮操作继续用于浏览消息

    # ------------------------------------------------------------------
    def _inline(self, text: str) -> str:  # 识别同一行里的代码和粗体
        text = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", text)  # 把反引号之间的文字标为行内代码
        text = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", text)  # 把成对双星号之间的内容加粗
        return text  # 交还处理好的这一段文字

    def _md(self, text: str) -> str:  # 把常用的 Markdown 写法转成 Qt 富文本
        if not text:  # 没有正文时
            return ""  # 不额外生成空标签
        out = html.escape(text)  # 先转义原文，防止用户文字被当作 HTML
        fences = []  # 暂存需要保持原样的代码块

        def keep_fence(match):  # 把代码块先从普通排版流程中抽出来
            fences.append(match.group(1))  # 只保存围栏内的代码内容
            return f"\x00FENCE{len(fences) - 1}\x00"  # 用带编号的标记占住原来的位置

        out = re.sub(r"```[a-zA-Z0-9_+-]*\n(.*?)```", keep_fence, out, flags=re.S)  # 一次匹配完整的多行代码块，暂时换成标记

        parts = []  # 按原顺序收集格式化后的片段
        list_mode = None  # 记录当前是否处在某种列表中
        for raw in out.split("\n"):  # 逐行识别标题和列表等格式
            line = raw.rstrip()  # 先去掉行尾空白
            if not line.strip():  # 遇到空行时先处理列表边界
                if list_mode:  # 前面有未结束的列表时
                    parts.append(f"</{list_mode}>")  # 补上对应的结束标签
                    list_mode = None  # 后面的文字重新按普通段落处理
                parts.append('<div style="height:7px"></div>')  # 用小段留白表示消息里的空行
                continue  # 空行不再参与其他格式匹配
            heading = re.match(r"^(#{1,4})\s*(.+)$", line)  # 识别开头有一到四个井号的标题
            if heading:  # 如果当前行是标题
                if list_mode:  # 标题前还有列表时
                    parts.append(f"</{list_mode}>")  # 先把上一个列表闭合
                    list_mode = None  # 清除上一个列表的类型
                level = len(heading.group(1))  # 井号数量决定标题级别
                size = {1: 30, 2: 26, 3: 22, 4: 19}[level]  # 一级标题最大，之后逐级减小
                parts.append(  # 将一整段标题放进输出列表
                    f'<p style="font-size:{self._fs(size)};font-weight:700;margin:16px 0 6px;">'  # 标题字号跟随聊天缩放，并在上方留白
                    f"{self._inline(heading.group(2))}</p>"  # 保留标题里原有的行内代码和粗体
                )  # 标题段落已经放好
                continue  # 这行不用再判断是否属于列表
            bullet = re.match(r"^\s*[-*]\s+(.+)$", line)  # 识别减号或星号开头的项目
            numbered = re.match(r"^\s*\d+[.)]\s+(.+)$", line)  # 识别数字后带点或右括号的项目
            if bullet or numbered:  # 两种列表都按项目逐行处理
                target = "ul" if bullet else "ol"  # 根据标记选择无序或有序列表
                if list_mode != target:  # 新开列表或列表类型变化时
                    if list_mode:  # 上一种列表还没结束时
                        parts.append(f"</{list_mode}>")  # 先补齐旧的结束标签
                    parts.append(f'<{target} style="margin:6px 0 6px 18px;">')  # 为新列表留出缩进和上下间距
                    list_mode = target  # 记住后续行可以沿用的列表类型
                parts.append(f'<li style="margin:3px 0;">{self._inline((bullet or numbered).group(1))}</li>')  # 去掉行首标记，保留列表正文里的行内样式
                continue  # 当前行已经处理完毕
            if list_mode:  # 普通段落前如果还有未结束的列表
                parts.append(f"</{list_mode}>")  # 先把列表标签收好
                list_mode = None  # 恢复普通段落状态
            parts.append(f'<p style="margin:6px 0;">{self._inline(line)}</p>')  # 把这行正文连同行内样式放进段落
        if list_mode:  # 全文最后一行仍属于列表时
            parts.append(f"</{list_mode}>")  # 补上最后缺少的结束标签

        rendered = "".join(parts)  # 把已排版的段落合并成一份富文本
        for index, code in enumerate(fences):  # 按先前保留的编号逐个放回代码块
            block = (  # 为每段代码生成独立的显示区域
                f'<pre style="background:{palette(self.theme)["panel"]};'  # 用主题的面板色区分代码与正文
                'border-radius:10px;padding:12px 14px;margin:10px 0;'  # 让代码四周留白，和普通段落分隔开
                f'font-family:Consolas,monospace;font-size:{self._fs(15)};'  # 选等宽字体，字号也随聊天区缩放
                'white-space:pre-wrap;">' + code + "</pre>"  # 保留代码里的空格和换行，过长时允许折行
            )  # 这段代码的样式已组装好
            rendered = rendered.replace(f"\x00FENCE{index}\x00", block)  # 用代码块替换正文中同编号的标记
        return rendered  # 返回可以交给 Qt 显示的消息

    def _block_html(self, kind: str, text: str, index=0) -> str:
        c = palette(self.theme)  # 取出当前主题所用的颜色
        if kind == "user":  # 用户自己输入的消息显示在右边
            previews = "".join(
                f'<p><a href="{key}" title="{tr("点击复制图片")}"><img src="{key}"/></a></p>'
                for key, (block, _, _) in self.images.items() if block == index)
            # 单元格随内容收缩，左侧留白限制长消息的最大宽度。
            return (  # 用表格确定用户气泡中正文的范围
                '<table align="right" cellspacing="0" cellpadding="0" '  # 让表格靠右，并取消默认单元格间距
                f'style="margin:14px 0 10px {self.viewport().width() // 4}px;">'  # 左侧留出四分之一宽度，让气泡不占满画面
                f'<tr><td style="padding:{self.BUBBLE_Y}px {self.BUBBLE_X}px;">'  # 为气泡上下和左右分别留出空白
                f'{previews}{self._md(text)}</td></tr></table>'
            )  # 气泡背景稍后按这张表的实际大小绘制
        if kind == "assistant":  # 助手回复按普通正文排版
            return (  # 给回复加一层独立的外框
                f'<div style="margin:12px 12px 16px 4px;color:{c["text"]};">'  # 沿用主题正文颜色，在上下留白
                f'{self._md(text)}</div>'  # 将回复里的标题、列表和代码转成富文本
            )  # 返回这条助手回复的显示内容
        if kind == "tool":  # 工具过程和结果单独用卡片显示
            return (  # 生成横跨聊天区的工具消息
                f'<table width="100%" cellspacing="0" cellpadding="0" style="margin:6px 0 10px 0;">'  # 表格占用可用宽度，前后略留空白
                f'<tr><td width="4"></td>'  # 左侧留出一条窄边
                f'<td style="background:{c["card"]};border:1px solid {c["line"]};'  # 中间用卡片底色和细线作边框
                f'padding:9px 13px;color:{c["muted"]};'  # 给输出留边距，字色弱于普通回复
                f'font-family:Consolas,monospace;font-size:{self._fs(15)};">{self._md(text)}</td>'  # 用等宽字体显示命令或文件操作信息
                f'<td width="12"></td></tr></table>'  # 右侧留一小段空白并结束表格
            )  # 返回工具消息卡片
        return (  # 其他消息按错误提示显示
            f'<div style="margin:8px 12px 12px 4px;background:{c["card"]};'  # 使用当前主题卡片底色
            f'border:1px solid #f6d5d0;border-radius:12px;padding:10px 14px;'  # 用浅红边框区分异常提示
            f'color:{c["danger"]};">{self._md(text)}</div>'  # 正文改用警示色并保留原有排版
        )  # 返回错误消息内容

    def _user_tables(self):  # 找出富文本文档里的用户消息气泡
        for table in self.document().rootFrame().childFrames():  # 遍历文档最外层的子框架
            if table.format().alignment() & Qt.AlignRight:  # 右对齐的表格用来放用户发言
                yield table  # 逐个交给布局或绘图流程处理

    def resizeEvent(self, event):  # 聊天区变宽或变窄时重算气泡边距
        bar = self.verticalScrollBar()  # 先取得纵向滚动条
        at_bottom = bar.value() == bar.maximum()  # 记下用户是否正在看最新消息
        super().resizeEvent(event)  # 让 Qt 先按新尺寸更新布局
        # 仅调整可用宽度，保留当前选区和滚动位置。
        for table in self._user_tables():  # 依次调整所有用户气泡
            fmt = table.format()  # 读取气泡当前的表格样式
            margin = self.viewport().width() // 4  # 重新计算应当预留的左侧空间
            if fmt.leftMargin() != margin:  # 只有边距变化时才重新排版
                fmt.setLeftMargin(margin)  # 将左边距改为当前宽度的四分之一
                table.setFormat(fmt)  # 把新格式应用回消息表格
        if at_bottom:  # 调整之前处在最底部时
            bar.setValue(bar.maximum())  # 调整后继续显示最新消息

    def paintEvent(self, event):  # 给用户消息的文字下面铺一层气泡背景
        # Qt 富文本表格不绘制圆角。先在文字下方绘制气泡，再由原生控件绘制文本和选区。
        painter = QPainter(self.viewport())  # 只在聊天区实际可见的表面绘制
        painter.setRenderHint(QPainter.Antialiasing)  # 使气泡的圆角平滑
        painter.setPen(Qt.NoPen)  # 取消描边，只留下底色
        painter.setBrush(QColor(palette(self.theme)["user_bubble"]))  # 选用当前主题的用户气泡颜色
        layout = self.document().documentLayout()  # 读取 Qt 排版后的消息位置
        for table in self._user_tables():  # 遍历右侧的用户消息
            rect = layout.frameBoundingRect(table)  # 取出这条消息在整个文档中的矩形
            # Qt 返回首个单元格内容的起点，宽度包含表格的左侧留白。
            fmt = table.format()  # 查询表格自身的留白
            rect.translate(-self.BUBBLE_X - self.horizontalScrollBar().value(),  # 横向位置要扣掉气泡内边距和滚动距离
                           -self.BUBBLE_Y - self.verticalScrollBar().value())  # 纵向也要扣除相同方向的偏移
            rect.setWidth(rect.width() - fmt.leftMargin())  # 宽度不应包含消息左边预留的区域
            rect.setHeight(rect.height() - fmt.topMargin() - fmt.bottomMargin())  # 高度中去掉两条消息之间的留白
            if not rect.intersects(QRectF(event.rect())):  # 这个气泡与本次重绘区域没有交集时
                continue  # 跳过它，避免额外绘图
            radius = min(20, rect.height() / 2)  # 圆角不能大于气泡高度的一半
            painter.drawRoundedRect(rect, radius, radius)  # 在算好的位置画出圆角底色
        painter.end()  # 结束背景绘制
        super().paintEvent(event)  # 最后让 Qt 在背景上绘制文字

    def render(self):  # 用当前消息重新生成整个聊天区
        c = palette(self.theme)  # 先取当前主题配色
        parts = [  # 准备承载整段会话的外层样式
            f'<div style="color:{c["text"]};'  # 使用主题默认正文颜色
            f"font-family:'Microsoft YaHei UI',sans-serif;"  # 优先选用支持中文的微软雅黑
            f'font-size:{self._fs(16)};line-height:1.95;">'  # 按聊天倍率设置字号，并留出行距
        ]  # 接下来依次追加会话内容
        if not self.blocks:  # 新会话还没有消息时
            hint = tr("在选定目录中查找代码、修改文件或运行测试") if self.work_mode else tr("直接聊天，或选择工作目录开始处理项目")
            parts.append(  # 准备一段居中的欢迎内容
                '<div style="margin:90px 28px 0 28px;text-align:center;">'  # 在窗口上方留出空间再开始显示
                f'<p style="font-size:{self._fs(28)};font-weight:700;color:{c["text"]};margin-bottom:10px;">'  # 使用更大、更醒目的问候标题
                f'{tr("今天帮你做些什么？")}</p>'
                f'<div style="font-size:{self._fs(15)};">{hint}</div></div>'
            )
        for key, (_, _, thumbnail) in self.images.items():
            self.document().addResource(QTextDocument.ImageResource, QUrl(key), thumbnail)
        for index, (kind, text) in enumerate(self.blocks):
            parts.append(self._block_html(kind, text, index))
        parts.append("</div>")  # 关闭最外层的富文本容器
        self.setHtml("".join(parts))  # 一次更新聊天区显示内容
        bar = self.verticalScrollBar()  # 取得重新排版后的滚动范围
        bar.setValue(bar.maximum())  # 自动滚到最后一条消息

    # ------------------------------------------------------------------
    def _copy_image(self, link):
        if link.toString() in self.images:
            QApplication.clipboard().setImage(image_from_url(self.images[link.toString()][1]))

    def add_user(self, text: str, attachments=(), render=True):
        for item in attachments:
            if item["kind"] == "image":
                url = item["url"]
                image = image_from_url(url)
                if image.isNull():
                    continue
                thumbnail = image.scaled(180, 126, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.images[f"attachment:{len(self.images)}"] = (len(self.blocks), url, thumbnail)
        self.blocks.append(("user", _user_caption(text, attachments)))
        if render:
            self.render()

    def start_assistant(self):  # 给新一轮助手回复留出位置
        self._assistant = len(self.blocks)  # 当前列表长度就是下一块消息的下标
        self.blocks.append(("assistant", ""))  # 先放入一条空回复，后续逐段补齐
        self.render()  # 显示新回复的位置

    def append_assistant(self, text: str):  # 将刚收到的一小段模型回复接在原文后面
        if self._assistant is None:  # 如果还没为本次回复留位置
            self.start_assistant()  # 先建立空的助手消息
        kind, old = self.blocks[self._assistant]  # 拿到正在更新的消息类型和已有文字
        self.blocks[self._assistant] = (kind, old + text)  # 只追加新内容，保留原来的发言人
        self.render()  # 让用户立即看到新增的文字

    def finish_assistant(self):  # 标记当前助手回复结束
        self._assistant = None  # 下一段独立回复需要新建消息块

    def add_tool(self, text: str):  # 在聊天区展示工具执行情况
        self.blocks.append(("tool", text))  # 用工具消息类型关联这段文字
        self.render()  # 按工具卡片样式刷新

    def add_error(self, text: str):  # 给聊天区追加一条错误提示
        self.blocks.append(("error", text))  # 把错误与普通回复分开记录
        self.render()  # 用警示样式展示错误

    def clear(self):  # 清空当前聊天视图
        self.blocks = []  # 移除视图里已有的消息块
        self.images.clear()
        self._assistant = None  # 取消对上一段回复位置的引用
        self.render()  # 重新显示无消息时的欢迎内容


# ---------------------------------------------------------------------------
class MainWindow(QMainWindow):  # 统一管理主窗口里的账号、会话和对话任务
    logout_requested = pyqtSignal()  # 用户主动要求退出登录时发出
    session_ended = pyqtSignal(str)  # 登录状态失效时把原因传给外层
    session_checked = pyqtSignal(str, object)  # 把后台检查使用的令牌和结果一起发回界面

    def __init__(self, api, payload: dict, app_settings: dict):  # 接收登录后的接口对象、账号资料和本机设置
        super().__init__()  # 先初始化 Qt 主窗口
        self.api = api  # 保留已登录的服务端连接
        apply_catalog(payload)  # 用登录时收到的数据更新模型列表
        self.account = payload.get("account") or {}  # 读取当前账号资料，缺失时使用空字典
        self.license = payload.get("license") or {}  # 读取当前卡密和授权状态
        self.settings = app_settings  # 保留启动时加载的用户偏好
        set_language(self.settings.get("language"))
        self.theme = self.settings.get("theme", "dark")
        self.scale = settings.font_scale(self.settings)  # 读取普通界面的文字倍率
        self.ui_scale = settings.ui_scale(self.settings)  # 控件和间距使用独立的缩放倍率
        self.session = None  # 还没有打开具体会话
        self.worker = None  # 当前没有正在执行的对话任务
        self.model = canonical_model(self.settings.get("last_model")) or MODEL_CATALOG[0]["id"]  # 兼容旧模型名，找不到时取列表第一项
        self.summaries = []

        self.setWindowTitle("Yvxin Agent")  # 设置程序在标题栏显示的名称
        self.setWindowIcon(QIcon(str(ICON_PATH)))  # 让标题栏和任务栏使用程序图标
        self._apply_window_size()  # 优先恢复上次窗口位置和大小
        self.setStyleSheet(stylesheet(self.theme, self.scale, self.ui_scale))  # 应用当前主题、字号和控件间距
        self._build_ui()  # 创建侧栏、聊天区和弹层
        self._apply_density()  # 按当前比例调整主要控件的实际尺寸
        self._reload_session_list()  # 从本地读取近期会话
        self._refresh_license_labels()  # 显示账号当前的使用线路和授权情况
        self.input.setFocus()
        self._check_expiry_notice()  # 检查是否需要提醒用户卡密即将到期
        self._session_error = ""  # 暂时没有收到会话失效原因
        self._checking_session = False  # 初始时没有正在等待的心跳请求
        self.session_checked.connect(self._handle_session_check)  # 让界面线程处理后台检查结果
        self.session_timer = QTimer(self)  # 创建跟随主窗口销毁的计时器
        self.session_timer.setInterval(10000)  # 每十秒检查一次登录状态
        self.session_timer.timeout.connect(self._check_session)  # 到时间后启动一次后台检查
        self.session_timer.start()  # 开始定期检查

    def _check_session(self):  # 查询当前账号是否仍然有效
        if self._checking_session or self._session_error or self._account_busy():
            return  # 不再重复发出请求
        token = self.api.refresh_token  # 先记下这次查询使用的刷新令牌
        if not token:  # 没有令牌可供检查时
            return  # 等下次定时器触发再说
        self._checking_session = True  # 标记有一个检查正在进行

        def check():  # 在线程中发出实际的会话请求
            message = ""  # 默认没有明确的失效原因
            try:  # 检查结束时一定要通知界面
                message = self.api.check_session(token, include_license=True) or ""  # 同时取授权信息，没收到结果则留空
            finally:  # 即使请求出错也结束本轮检查
                self.session_checked.emit(token, message)  # 带回原令牌以便区分迟到的响应

        threading.Thread(target=check, daemon=True).start()  # 让查询在后台运行，不拖住窗口关闭

    def _handle_session_check(self, token, message):  # 在界面上处理本轮会话检查结果
        self._checking_session = False  # 允许下次定时检查继续运行
        # 忽略旧窗口或刚轮换的令牌返回的过期结果。
        if not self.session_timer.isActive() or token != self.api.refresh_token or self._account_busy():
            return  # 忽略旧登录对应的结果
        if isinstance(message, dict):  # 返回字典表示拿到了授权资料
            self._update_license(message)
        elif message:  # 非空的文字结果是登录失效原因
            self._end_session(message)  # 按这个原因结束本次会话

    def _update_license(self, info):
        if info != self.license:
            self.license = info
            self._refresh_license_labels()
            self._hide_model_popup()
            self._populate_models()
            if self.settings_panel:
                self.settings_panel.update_license(info)

    def _end_session(self, message):  # 登录失效后停止任务并清除本机凭据
        if self._session_error:  # 已经开始退出流程时
            return  # 避免重复发信号或停止任务
        self._session_error = message  # 留住失效原因，等待后台任务收尾
        self.session_timer.stop()  # 停止后续心跳请求
        registry_store.clear_tokens()  # 移除操作系统里记住的登录令牌
        self.api.access_token = self.api.refresh_token = ""  # 当前客户端对象也不能继续使用旧令牌
        if self.worker:  # 如果此时还有对话任务
            self.worker.stop()  # 先要求后台停止执行
            self.centralWidget().setEnabled(False)  # 暂时禁止界面发起新操作
            self.overlay.open_message(tr("登录已失效"), message)
        else:  # 没有任务需要等待时
            self.session_ended.emit(message)  # 直接通知外层回到登录流程


    # ------------------------------------------------------------------
    def _apply_window_size(self):  # 恢复上次的窗口大小，必要时重新居中
        """窗口占屏幕可用区域的约 88%，并居中；过小的历史尺寸自动忽略。"""  # 旧尺寸太小时按当前可用屏幕重新计算
        screen = QApplication.primaryScreen()  # 找到系统主显示器
        avail = screen.availableGeometry() if screen else None  # 排除任务栏等系统占用的区域
        saved_geo = self.settings.get("window")  # 读取上次退出时保存的窗口位置
        if saved_geo:  # 存在历史窗口数据时
            from PyQt5.QtCore import QByteArray  # 使用 Qt 的字节数组解析已保存的内容
            self.restoreGeometry(QByteArray.fromBase64(saved_geo.encode()))  # 解开 Base64 后还原窗口位置和尺寸
            if avail and self.width() < avail.width() * 0.65:  # 旧宽度不到屏幕可用宽度的 65% 时
                saved_geo = None  # 放弃这份偏小的旧尺寸
        if not saved_geo and avail:  # 没有合适的旧尺寸但能确定屏幕范围时
            width = min(1180, int(avail.width() * 0.90))  # 默认使用九成屏宽，最大 1180 像素
            height = min(800, int(avail.height() * 0.88))  # 高度取可用区域的 88%，最大 800 像素
            self.resize(width, height)  # 应用刚计算的大小
            frame = self.frameGeometry()  # 取出包含窗口边框的矩形
            frame.moveCenter(avail.center())  # 把边框中心对齐到屏幕可用区中心
            self.move(frame.topLeft())  # 移动窗口到计算好的位置

    # ------------------------------------------------------------------
    # 建立侧栏和主工作区，再连接窗口交互。
    def _build_ui(self):  # 组装主窗口里的分栏和悬浮控件
        root = QWidget()  # 为整块工作区创建外层容器
        root.setObjectName("Root")  # 让主背景匹配当前主题
        self.setCentralWidget(root)  # 设为主窗口的中心内容
        self.settings_panel = None
        self.pages = outer = QStackedLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)  # 让侧栏和聊天区贴近窗口边缘
        outer.setSpacing(0)  # 去掉默认的布局空隙

        self.splitter = QSplitter(Qt.Horizontal)  # 用可拖动的分隔条划分左右区域
        self.splitter.setHandleWidth(7)  # 给拖动操作留出七像素宽度
        self.splitter.setChildrenCollapsible(False)  # 避免任意一栏被拖到完全消失
        self.sidebar_icons = []
        self.sidebar = self._build_sidebar()
        self.splitter.addWidget(self.sidebar)
        self.splitter.addWidget(self._build_main())  # 右侧装入聊天工作区
        self.splitter.setStretchFactor(0, 0)  # 调整窗口时尽量维持侧栏宽度
        self.splitter.setStretchFactor(1, 1)  # 多余宽度交给聊天区域
        self.splitter.splitterMoved.connect(self._on_splitter_moved)
        self._set_sidebar_visible(not self.settings.get("sidebar_hidden", False))
        outer.addWidget(self.splitter)  # 将分栏放进工作区布局

        self.overlay = Overlay(root)  # 让设置和消息在工作区内显示
        self.menu_catcher = ClickCatcher(root)  # 用透明控件接收用户菜单外的点击
        self.menu_catcher.setStyleSheet("background: transparent;")  # 不遮住菜单后面的内容
        self.menu_catcher.hide()  # 未打开菜单时不拦截鼠标
        self.menu_catcher.clicked.connect(self._hide_user_menu)  # 点到用户菜单外面时收起菜单
        self.user_menu = self._build_user_menu(root)  # 提前构建账号操作菜单
        self.model_popup = None  # 模型选择列表等到打开时再创建
        self.model_catcher = ClickCatcher(root)  # 模型选择弹窗也有独立的点击区域
        self.model_catcher.setStyleSheet("background: transparent;")  # 透明区域只负责接收点击
        self.model_catcher.hide()  # 默认不拦住正常的聊天操作
        self.model_catcher.clicked.connect(self._hide_model_popup)  # 点击空白位置时关闭模型选择
        self.toast = QLabel("", root)  # 准备一个显示短提示的文字控件
        self.toast.setObjectName("Toast")  # 套用悬浮提示的深色背景
        self.toast.hide()  # 有提示内容时再显示
        self.refresh_copy = bind_shell(root, (self.top_title, self.project_btn, self.perm_btn))
        self.top_title.setText(tr("新对话"))
        self._refresh_context()

    def _apply_density(self):  # 用户调整缩放后重新计算常用控件的尺寸
        """即时更新主要控件，文字放大时同时给控件足够的高度。"""  # 文字和控件中放得更大的一方决定需要的空间
        factor = max(self.ui_scale, self.scale)  # 取两种倍率中较大的值，避免文字被裁掉
        self.top_bar.setMinimumHeight(round(52 * factor))  # 给顶栏留出足够的标题高度
        self.sidebar.layout().setSpacing(2 if factor > 1.2 else 4)
        self.session_list.setMinimumHeight(round(38 * factor))
        self._apply_chat_layout()
        diameter = 2 * round(20 * factor)
        for button in (self.attach_btn, self.send_btn, self.stop_btn):
            button.setFixedSize(diameter, diameter)  # 宽高取相同值，让按钮保持正圆
        for button in (self.model_button, self.perm_btn):  # 模型和权限按钮带文字，单独算高度
            button.setFixedHeight(2 * round(17 * factor))  # 用两倍圆角半径确定按钮高度
        self._refresh_sidebar_icons()

    def _apply_chat_layout(self):
        dark = self.theme == "dark"
        inset = 48 if dark else 24
        self.bottom_layout.setContentsMargins(inset, 2, inset, 12)
        self.input.setFixedHeight(round((68 if dark else 88) * max(self.scale, self.ui_scale)))
        self.attachments.update_style(self.theme, max(self.scale, self.ui_scale))

    def _set_sidebar_visible(self, visible):
        self.sidebar.setVisible(visible)
        self.show_sidebar_btn.setVisible(not visible)
        if visible:
            width = self.settings.get("sidebar_width", 240)
            if not isinstance(width, int):
                width = 240
            total = max(self.width(), 1)
            width = max(210, min(width, int(total * .4)))
            self.splitter.setSizes([width, max(1, total - width - self.splitter.handleWidth())])

    def _toggle_sidebar(self):
        self._hide_user_menu()
        self._hide_model_popup()
        visible = self.sidebar.isHidden()
        if not visible:
            self.settings["sidebar_width"] = self.splitter.sizes()[0]
        self._set_sidebar_visible(visible)
        self.settings["sidebar_hidden"] = not visible
        settings.save(self.settings)
        self.input.setFocus()

    def _on_splitter_moved(self, _pos, _index):  # 用户拖动分隔线后记录新的侧栏宽度
        total = self.splitter.width()  # 获取两栏可用总宽度
        sizes = self.splitter.sizes()  # 读出当前各栏的实际宽度
        if len(sizes) != 2 or total <= 0 or self.sidebar.isHidden():
            return  # 暂时不写入设置
        maximum = int(total * 0.4)   # 最大 4:6  # 给主聊天区至少留下六成宽度
        minimum = 210  # 侧栏也要能放下常用操作
        left = max(minimum, min(sizes[0], maximum))  # 把拖动后的宽度限制到允许范围
        if left != sizes[0]:  # 拖动超出边界时
            self.splitter.setSizes([left, total - left])  # 让分隔线回到最近的允许位置
        self.settings["sidebar_width"] = left  # 保留修正后的侧栏宽度
        settings.save(self.settings)  # 下次启动时仍沿用用户选择

    def _constrain_splitter(self):  # 窗口缩放时也要重新检查两栏比例
        if not hasattr(self, "sidebar") or self.sidebar.isHidden():
            return  # 等分栏创建完成后再计算
        total = self.splitter.width()  # 读出变化后的总宽度
        sizes = self.splitter.sizes()  # 读取当前左右两栏的分配情况
        if len(sizes) != 2 or total <= 0:  # 没有完整的两栏或宽度还不可用时
            return  # 保留现状
        maximum = int(total * 0.4)  # 侧栏最多使用当前宽度的四成
        left = max(210, min(sizes[0], maximum))  # 同时保证侧栏至少能放下按钮
        if left != sizes[0]:  # 只有宽度越界才调整
            self.splitter.setSizes([left, total - left])  # 将其余空间重新交给聊天区

    def _build_sidebar(self):  # 组装侧栏的导航、历史对话和账号入口
        side = QFrame()  # 创建独立的侧栏面板
        side.setObjectName("Sidebar")  # 应用侧栏背景样式
        side.setMinimumWidth(210)  # 拖动时也要保证基本显示宽度
        layout = QVBoxLayout(side)  # 从上到下排列各个分区
        layout.setContentsMargins(12, 16, 10, 12)  # 在侧栏内部留出边距
        brand = QHBoxLayout()  # 准备顶部产品信息行
        brand.setContentsMargins(4, 0, 4, 12)  # 标题和下方导航稍微隔开
        text = QVBoxLayout()  # 将产品名和版本号上下排列
        text.setSpacing(0)  # 两行文字之间不额外留空
        name = QLabel("Yvxin Agent")  # 显示应用名称
        name.setObjectName("Brand")  # 名称使用较粗的标题字体
        ver = QLabel(f"V{APP_VERSION}")  # 显示当前客户端版本
        ver.setObjectName("BrandVersion")  # 版本号使用次要文字样式
        text.addWidget(name)  # 先显示产品名
        text.addWidget(ver)  # 版本放在产品名下方
        brand.addLayout(text)  # 把两行文字装进顶部布局
        brand.addStretch(1)  # 将顶部信息靠左摆放
        self.hide_sidebar_btn = self._icon_button("sidebar", "收起侧栏", self._toggle_sidebar)
        brand.addWidget(self.hide_sidebar_btn)
        layout.addLayout(brand)  # 把产品信息放在侧栏最前面

        layout.addWidget(self._nav_button("new", "新建对话", self._new_session, primary=True))
        layout.addSpacing(5)
        layout.addWidget(self._nav_button("assistant", "助理   BETA", self._show_assistant_info))
        layout.addWidget(self._nav_button("models", "模型与密钥", lambda: self._open_settings("keys")))
        layout.addWidget(self._nav_button("history", "对话记录", self._open_talk_dir))
        layout.addSpacing(10)

        directory = QHBoxLayout()
        directory.setContentsMargins(9, 0, 2, 0)
        directory.setSpacing(8)
        directory.addWidget(self._icon_label("folder"))
        label = QLabel("工作目录")
        label.setObjectName("SectionTitle")
        directory.addWidget(label, 1)
        self.add_workdir_btn = self._icon_button("plus", "创建项目或添加已有文件夹", self._create_project)
        directory.addWidget(self.add_workdir_btn)
        layout.addLayout(directory)
        self.session_list = SessionList()
        self.session_list.selected.connect(self._select_session)
        self.session_list.collapsed.connect(self._save_folds)
        self.session_list.project_menu.connect(self._project_menu)
        self.session_list.customContextMenuRequested.connect(self._session_menu)  # 收到右键请求时显示会话操作
        layout.addWidget(self.session_list, 1)  # 将侧栏剩余高度留给可滚动的会话记录

        self.promo = ClickableFrame()  # 创建整块都可以点击的授权卡片
        self.promo.setObjectName("Promo")  # 使用主题里的圆角卡片样式
        self.promo.setCursor(Qt.PointingHandCursor)  # 通过手形指针提示可以点击
        self.promo.clicked.connect(self._open_license_page)  # 点击后打开卡密和授权页面
        promo_layout = QVBoxLayout(self.promo)  # 把卡片里的信息纵向排列
        promo_layout.setContentsMargins(12, 10, 12, 10)  # 给四边留出内边距
        promo_layout.setSpacing(3)  # 三行内容之间保持紧凑
        top = QHBoxLayout()  # 在首行并排显示标题和指示箭头
        top.addWidget(self._icon_label("card", "text"))
        promo_title = QLabel("卡密与授权")
        promo_title.setObjectName("PromoTitle")
        promo_title.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # 点到标题上也算点击卡片
        arrow = QLabel("›")  # 提示用户这里还能继续打开
        arrow.setStyleSheet("font-size:19px;color:#9a9a94;")  # 用偏浅的颜色显示方向箭头
        arrow.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # 让箭头上的点击传给卡片
        top.addWidget(promo_title)  # 标题在左边
        top.addStretch(1)  # 把箭头推到卡片右边
        top.addWidget(arrow)  # 加入可继续操作的提示箭头
        promo_layout.addLayout(top)  # 把标题行放在卡片顶部
        self.promo_value = QLabel("未绑定卡密")  # 尚未读取授权时先显示未绑定
        self.promo_value.setObjectName("PlanValue")  # 用大号文字突出当前套餐
        self.promo_value.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # 避免套餐文字挡住卡片点击
        self.promo_tail = QLabel()
        self.promo_tail.setObjectName("PlanSub")
        self.promo_tail.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.promo_values = QHBoxLayout()
        self.promo_values.setSpacing(4)
        self.promo_values.addWidget(self.promo_value, 1)
        self.promo_values.addWidget(self.promo_tail)
        promo_layout.addLayout(self.promo_values)
        self.promo_sub = QLabel("使用自己的 API Key")  # 默认提示可用自己的密钥
        self.promo_sub.setObjectName("PlanSub")  # 使用套餐补充说明的样式
        self.promo_sub.setWordWrap(True)  # 较长的授权说明自动换行
        self.promo_sub.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # 允许点击说明区域进入详情
        promo_layout.addWidget(self.promo_sub)  # 加入授权补充信息
        layout.addSpacing(8)  # 把卡片和上面的会话列表隔开
        layout.addWidget(self.promo)  # 将授权卡片放进侧栏靠下的位置

        self.user_row = ClickableFrame()  # 把当前用户信息做成一整行可点击的入口
        self.user_row.setObjectName("UserRow")  # 对应账号行的悬停样式
        self.user_row.setCursor(Qt.PointingHandCursor)  # 鼠标移上时提示可点击
        self.user_row.clicked.connect(self._toggle_user_menu)  # 点击一次展开，再点一次收起用户菜单
        user_row = QHBoxLayout(self.user_row)
        user_row.setContentsMargins(10, 6, 10, 6)
        avatar = self._account_avatar(32)
        info = QVBoxLayout()  # 邮箱和登录状态分两行摆放
        info.setSpacing(1)  # 让两行文字紧凑一些
        email_label = ElidedLabel(self.account.get("email") or "")
        email_label.setObjectName("SidebarAccount")  # 账号使用侧栏里的加粗样式
        state_label = QLabel("已登录 · 单设备")  # 提示当前处在单设备登录状态
        state_label.setObjectName("BrandVersion")  # 状态小字沿用版本号的样式
        info.addWidget(email_label)  # 邮箱在上方
        info.addWidget(state_label)  # 登录状态放在邮箱下面
        chevron = QLabel("∧")  # 准备用来提示菜单方向的箭头
        chevron.setObjectName("SidebarChevron")  # 选用较浅的箭头颜色
        user_row.addWidget(avatar)  # 把头像放在账号行左边
        user_row.addLayout(info, 1)  # 中间尽量给邮箱留足空间
        user_row.addWidget(chevron)  # 箭头放在最右边
        layout.addWidget(self.user_row)  # 把账号入口放在侧栏底部
        return side  # 返回装配好的整个侧栏

    def _account_avatar(self, size):
        label = self._icon_label("user", "text")
        label.setFixedSize(size, size)
        label.setAlignment(Qt.AlignCenter)
        label.setObjectName("UserAvatar")
        return label

    def _icon_label(self, icon, role="muted"):
        label = QLabel()
        label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.sidebar_icons.append((label, icon, role))
        return label

    def _icon_button(self, icon, text, handler):
        button = QPushButton()
        button.setObjectName("SidebarAction")
        button.setAccessibleName(text)
        button.setToolTip(text)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(handler)
        self.sidebar_icons.append((button, icon, "text"))
        return button

    def _refresh_sidebar_icons(self):
        colors = palette(self.theme)
        factor = max(self.ui_scale, self.scale)
        size = round(18 * factor)
        for widget, icon, role in self.sidebar_icons:
            icon_size = round(widget.width() * .61) if icon == "user" else size
            pixmap = sidebar_pixmap(icon, colors[role], icon_size)
            if icon == "user":
                widget.setStyleSheet(f"background:{colors['accent_soft']};border-radius:{widget.width() // 2}px;")
            if isinstance(widget, QLabel):
                widget.setPixmap(pixmap)
            else:
                widget.setIcon(QIcon(pixmap))
                widget.setIconSize(QSize(size, size))
                if widget.objectName() == "SidebarAction":
                    side = round(32 * factor)
                    widget.setFixedSize(side, side)
        self._populate_sidebar()
        self._refresh_context()

    def _nav_button(self, icon: str, text: str, handler, primary: bool = False) -> QPushButton:
        button = QPushButton(text)
        self.sidebar_icons.append((button, icon, "text"))
        button.setObjectName("NavPrimary" if primary else "Nav")  # 主操作与普通导航使用不同字重
        button.setCursor(Qt.PointingHandCursor)  # 鼠标移上时显示手形
        button.clicked.connect(handler)  # 把按钮连接到各自的导航操作
        return button  # 交给侧栏布局安排位置

    def _menu_button(self, icon: str, text: str, handler, danger: bool = False) -> QPushButton:
        button = QPushButton(text)
        self.sidebar_icons.append((button, icon, "danger" if danger else "text"))
        button.setObjectName("MenuDanger" if danger else "MenuBtn")  # 有风险的操作使用警示色
        button.setCursor(Qt.PointingHandCursor)  # 让用户知道这行可以点击

        def clicked():  # 规定点击菜单项时的处理顺序
            self._hide_user_menu()  # 先收起账号菜单
            handler()  # 再执行这个菜单项负责的动作

        button.clicked.connect(clicked)  # 将上面的处理函数绑定到按钮
        return button  # 返回可以加入菜单的控件

    def _build_user_menu(self, parent):  # 创建账号头像上方的弹出菜单
        menu = QFrame(parent)  # 让菜单随主工作区一起管理
        menu.setObjectName("UserMenu")  # 应用用户菜单的圆角和背景
        menu.hide()  # 用户点击账号入口时再显示
        layout = QVBoxLayout(menu)  # 纵向排列账号信息和各项操作
        layout.setContentsMargins(16, 14, 16, 14)  # 让菜单内容和边缘留出距离
        layout.setSpacing(8)  # 分开相邻操作项

        header = QHBoxLayout()  # 并排显示头像和登录资料
        header.setSpacing(10)  # 在头像与文字之间留一点空隙
        avatar = self._account_avatar(50)
        info = QVBoxLayout()  # 文字信息上下排列
        info.setSpacing(1)  # 让账号和状态靠近一点
        email = QLabel(self.account.get("email", ""))  # 显示当前登录账号的邮箱
        email.setObjectName("AccountEmail")  # 邮箱使用相对醒目的文字
        state = QLabel("已登录 · 单设备保护中")  # 在账号下方提示单设备保护
        state.setObjectName("MenuHint")  # 使用较淡的辅助文字样式
        info.addWidget(email)  # 先摆放邮箱
        info.addWidget(state)  # 再放登录状态
        header.addWidget(avatar)  # 左边显示头像
        header.addLayout(info, 1)  # 右边的空间给账号信息
        layout.addLayout(header)  # 把整行放在菜单顶部
        layout.addSpacing(2)  # 与授权卡片拉开一点距离

        plan = QFrame()  # 用一张小卡片显示套餐详情
        plan.setObjectName("UserPlan")  # 和普通菜单项用不同背景
        plan_layout = QVBoxLayout(plan)  # 按顺序摆放标题、状态和兑换入口
        plan_layout.setContentsMargins(14, 12, 14, 12)  # 在套餐卡片里留些空白
        plan_layout.setSpacing(2)  # 让几行套餐信息靠近显示
        self.menu_plan_title = QLabel("卡密与授权")
        self.menu_plan_title.setObjectName("PlanTitle")
        self.menu_plan_value = QLabel("未绑定卡密")  # 在读取授权前先按未绑定显示
        self.menu_plan_value.setObjectName("PlanValue")  # 用大字显示当前套餐或状态
        self.menu_plan_sub = QLabel("使用自己的 API Key")  # 尚无卡密时提示可以用个人密钥
        self.menu_plan_sub.setObjectName("PlanSub")  # 用较浅的字色显示附加说明
        self.menu_plan_sub.setWordWrap(True)  # 长说明根据卡片宽度折行
        upgrade = QPushButton("升级 / 兑换卡密")  # 提供购买升级或兑换卡密的入口
        upgrade.setObjectName("Primary")  # 把兑换按钮作为卡片主操作
        upgrade.setMinimumHeight(40)  # 保证按钮有足够高度
        upgrade.setCursor(Qt.PointingHandCursor)  # 悬停时显示手形

        def open_license():  # 从账号菜单进入授权页
            self._hide_user_menu()  # 先收起菜单
            self._open_license_page()  # 再让浏览器打开兑换页面

        upgrade.clicked.connect(open_license)  # 将兑换入口绑定到刚才的操作
        plan_layout.addWidget(self.menu_plan_title)
        plan_layout.addWidget(self.menu_plan_value)  # 接着显示当前授权情况
        plan_layout.addWidget(self.menu_plan_sub)  # 再补充剩余时间或使用方式
        plan_layout.addSpacing(6)  # 在操作按钮上方稍作留白
        plan_layout.addWidget(upgrade)  # 将兑换按钮放在卡片最下方
        layout.addWidget(plan)  # 把卡片加入账号菜单
        layout.addSpacing(2)  # 与下方操作列表稍微隔开

        layout.addWidget(self._menu_button("settings", "设置", self._open_settings))
        layout.addWidget(self._menu_button("user", "用户账户信息", self._open_settings))
        layout.addWidget(self._menu_button("history", "对话记录", self._open_talk_dir))

        appearance = QHBoxLayout()  # 把两种主题选择放在同一行
        appearance.setContentsMargins(10, 2, 6, 2)  # 让外观一行与菜单文字对齐
        appearance.addWidget(self._icon_label("appearance", "text"))
        appearance.addWidget(QLabel("外观"))  # 在左侧标明这一组按钮的作用
        appearance.addStretch(1)  # 把选项推到右边
        self.theme_light_btn = QPushButton("浅色")  # 创建浅色主题选项
        self.theme_light_btn.setObjectName("Chip")  # 用小型切换按钮样式
        self.theme_light_btn.setCheckable(True)  # 允许按钮显示选中状态
        self.theme_light_btn.clicked.connect(lambda: self._set_theme("light"))  # 点击后切换到浅色主题
        self.theme_dark_btn = QPushButton("深色")  # 创建深色主题选项
        self.theme_dark_btn.setObjectName("Chip")  # 沿用浅色按钮的外形
        self.theme_dark_btn.setCheckable(True)  # 让深色按钮也能显示选中状态
        self.theme_dark_btn.clicked.connect(lambda: self._set_theme("dark"))  # 点击后切换到深色主题
        appearance.addWidget(self.theme_light_btn)  # 左边放浅色模式
        appearance.addWidget(self.theme_dark_btn)  # 右边放深色模式
        layout.addLayout(appearance)  # 将主题选择行加入账号菜单
        language = QHBoxLayout()
        language.setContentsMargins(10, 2, 6, 2)
        language.addWidget(self._icon_label("language", "text"))
        language.addWidget(QLabel("语言"))
        language.addStretch()
        self.languages = language_buttons(menu, language, self._set_language)
        layout.addLayout(language)

        line = QFrame()  # 准备用细线隔开退出操作
        line.setFixedHeight(1)  # 分隔线只占一像素高度
        line.setObjectName("MenuDivider")
        layout.addWidget(line)
        layout.addWidget(self._menu_button("logout", "退出登录", self._logout, danger=True))

        shadow = QGraphicsDropShadowEffect(menu)  # 为弹出菜单加一层阴影
        shadow.setBlurRadius(28)  # 把阴影边缘处理得柔和一些
        shadow.setOffset(0, 8)  # 让阴影稍微向下偏移
        shadow.setColor(QColor(20, 20, 18, 60))  # 选用半透明的深色阴影
        menu.setGraphicsEffect(shadow)  # 将阴影应用到整个菜单
        self._update_theme_buttons()  # 按照当前主题选中对应按钮
        return menu  # 把准备好的菜单交还主界面

    def _toggle_user_menu(self):  # 点击侧栏底部的账号行时切换菜单
        if self.user_menu.isVisible():  # 菜单已经打开时
            self._hide_user_menu()  # 再次点击就收起来
            return  # 这次不再重复打开
        self._hide_model_popup()  # 先关掉可能挡在前面的模型列表
        parent = self.centralWidget()  # 取主工作区作为定位的参考
        self.menu_catcher.setGeometry(parent.rect())  # 让点击捕获区覆盖整个工作区
        self.menu_catcher.show()  # 开始监听菜单外的点击
        self.menu_catcher.raise_()  # 让透明层盖在原有控件上方
        width = 400  # 指定账号菜单的显示宽度
        self.user_menu.setFixedWidth(width)  # 先固定宽度，便于计算文字换行
        self.user_menu.adjustSize()  # 根据菜单内容调整尺寸
        height = self.user_menu.sizeHint().height()  # 取出排版后建议占用的高度
        point = self.user_row.mapTo(parent, QPoint(0, 0))  # 把账号入口的位置换算到主工作区
        x = max(8, point.x() - 4)  # 与账号行略微错开，并保留左侧空白
        y = max(60, point.y() - height - 10)  # 放在账号入口上方，避免顶到窗口上沿
        self.user_menu.setGeometry(x, y, width, height)  # 应用算好的位置与尺寸
        self.user_menu.show()  # 显示菜单
        self.user_menu.raise_()  # 把它放到透明点击层前面

    def _hide_user_menu(self):  # 关闭账号菜单并恢复工作区点击
        if hasattr(self, "user_menu"):  # 窗口尚未建完时菜单可能还不存在
            self.user_menu.hide()  # 隐藏菜单内容
            self.menu_catcher.hide()  # 同时移除拦截空白点击的透明层

    def _set_language(self, code):
        if self.settings.get("language") != code:
            self.settings["language"] = code
            settings.save(self.settings)
        set_language(code)
        self.languages.button(int(english())).setChecked(True)
        self.refresh_copy()
        self.top_title.setText(chat_title(self.session or {}))
        self._populate_sidebar()
        self._refresh_context()
        self._refresh_license_labels()
        self._update_model_button()
        self._update_perm_button()
        if self.worker:
            self.route_label.setText(tr("正在处理…"))
        if self.user_menu.isVisible():
            self._hide_user_menu()
            self._toggle_user_menu()

    def _update_theme_buttons(self):  # 让两个主题按钮与实际主题保持一致
        if hasattr(self, "theme_light_btn"):  # 界面已创建主题按钮时再更新
            self.theme_light_btn.setChecked(self.theme != "dark")  # 当前不是深色时选中浅色
            self.theme_dark_btn.setChecked(self.theme == "dark")  # 深色模式仅选中深色按钮

    def _set_theme(self, theme: str):  # 切换主题并立即更新窗口各部分
        if theme == self.theme:  # 点击的是当前主题时
            return  # 无需再次保存或刷新
        self.theme = theme  # 先记下新主题供其他控件读取
        self.settings["theme"] = theme  # 同步更新本地设置项
        settings.save(self.settings)  # 下次打开程序沿用这个选择
        self.setStyleSheet(stylesheet(self.theme, self.scale, self.ui_scale))  # 用新配色重新应用界面样式
        self.chat.set_theme(self.theme)  # 让已有的聊天气泡也换色
        self._apply_chat_layout()
        self._refresh_sidebar_icons()
        self._update_model_button()  # 有些模型的图标要跟着切换
        self._refresh_license_labels()  # 重新套用授权状态文字的颜色
        self._update_theme_buttons()  # 切换菜单中的选中标记
        self._toast(tr("已切换为深色模式") if theme == "dark" else tr("已切换为浅色模式"))

    def _build_main(self):  # 创建右侧聊天工作区
        main = QWidget()  # 将标题、聊天和消息输入放在同一容器
        layout = QVBoxLayout(main)  # 从上到下安排这三块区域
        layout.setContentsMargins(0, 0, 0, 0)  # 各区分别设置留白，外层不重复添加
        layout.setSpacing(0)  # 让聊天内容尽量利用可用高度

        top = QWidget()  # 创建顶部标题栏
        top.setObjectName("ChatHeader")
        self.top_bar = top  # 保留顶栏，便于缩放时调整高度
        top.setMinimumHeight(52)  # 给标题文字预留基本高度
        top_layout = QHBoxLayout(top)  # 左右摆放标题和复制按钮
        top_layout.setContentsMargins(24, 0, 24, 0)  # 标题栏两边各留出一段空白
        top_layout.setSpacing(8)  # 标题与按钮之间保持距离
        self.show_sidebar_btn = self._icon_button("sidebar", "展开侧栏", self._toggle_sidebar)
        top_layout.addWidget(self.show_sidebar_btn)
        self.top_title = QLabel("新对话")  # 还没有选中会话时显示新对话
        self.top_title.setObjectName("TopTitle")  # 用大号字体突出当前聊天名称
        top_layout.addWidget(self.top_title)  # 标题靠左排列
        top_layout.addStretch(1)  # 把复制按钮推到最右端
        copy_btn = QPushButton("复制对话")  # 提供整段复制的入口
        copy_btn.setObjectName("IconBtn")  # 套用顶栏操作按钮的样式
        copy_btn.setCursor(Qt.PointingHandCursor)  # 鼠标经过时显示手形
        copy_btn.clicked.connect(self._copy_conversation)  # 点击后把对话放进剪贴板
        top_layout.addWidget(copy_btn)  # 将复制按钮放到顶栏末尾
        layout.addWidget(top)  # 顶栏放在工作区上方

        self.chat = ChatView(self.theme, settings.chat_scale(self.settings))  # 用当前主题和独立聊天字号创建消息区
        layout.addWidget(self.chat, 1)  # 把多出来的可用高度都给聊天区

        bottom = QWidget()  # 建立底部输入和操作区域
        bottom_layout = QVBoxLayout(bottom)  # 上下放置提醒、输入框与页脚
        self.bottom_layout = bottom_layout
        bottom_layout.setSpacing(0)

        # 使用独立提示栏，不覆盖正在进行的工具审批或设置弹窗。
        self.card_warning = QLabel()  # 给卡密异常预留提示位置
        self.card_warning.setTextFormat(Qt.PlainText)  # 按原文显示原因，不解析为网页标签
        self.card_warning.setWordWrap(True)  # 较长的提示可以折行
        self.card_warning.setStyleSheet("background:#fff1e7;color:#913914;padding:8px;border-radius:8px;")  # 用浅橙底和深色字提醒用户
        self.card_warning.hide()  # 没有异常时不占位置
        bottom_layout.addWidget(self.card_warning)  # 将卡密提醒放在输入区最上方
        bar = QFrame()
        bar.setObjectName("ContextBar")
        modes = QHBoxLayout(bar)
        modes.setContentsMargins(8, 6, 8, 6)
        modes.setSpacing(3)
        self.chat_mode_btn = QPushButton("对话")
        self.work_mode_btn = QPushButton("工作")
        for button, name, label in ((self.chat_mode_btn, "chats", "对话模式"),
                                    (self.work_mode_btn, "computer", "工作模式")):
            button.setCheckable(True)
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.setCursor(Qt.PointingHandCursor)
            self.sidebar_icons.append((button, name, "text"))
            modes.addWidget(button)
        self.chat_mode_btn.clicked.connect(lambda: self._set_context(""))
        self.work_mode_btn.clicked.connect(self._enter_work)
        self.project_btn = QPushButton()
        self.project_btn.setObjectName("ProjectChoice")
        self.project_btn.setCursor(Qt.PointingHandCursor)
        self.project_btn.clicked.connect(self._workdir_menu)
        self.sidebar_icons.append((self.project_btn, "folder", "text"))
        project_layout = QHBoxLayout(self.project_btn)
        project_layout.setContentsMargins(0, 0, 4, 0)
        project_layout.addStretch()
        project_layout.addWidget(self._icon_label("down"))
        modes.addWidget(self.project_btn)
        self.route_label = ElidedLabel("")
        self.route_label.setObjectName("Route")
        self.route_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        modes.addWidget(self.route_label, 1)
        bar_wrap = QHBoxLayout()
        bar_wrap.setContentsMargins(12, 0, 12, 0)
        bar_wrap.addWidget(bar)
        bottom_layout.addLayout(bar_wrap)

        input_card = QFrame()  # 把消息输入与相关操作放在一张卡片里
        input_card.setObjectName("InputCard")  # 使用主题中的输入卡片外观
        card_layout = QVBoxLayout(input_card)  # 上下排列文本框和按钮行
        card_layout.setContentsMargins(12, 8, 12, 12)  # 留出卡片内侧的空白
        card_layout.setSpacing(4)  # 让输入框和操作栏保持紧凑

        self.attachments = AttachmentBar()
        self.attachments.notice.connect(self._toast)
        card_layout.addWidget(self.attachments)
        self.input = MessageInput()
        self.input.image_pasted.connect(self.attachments.add_image)
        self.input.paths_pasted.connect(self.attachments.add_paths)
        self.input.setObjectName("Input")  # 套用输入框的专用字体和边距
        self.input.setPlaceholderText("描述任务，或粘贴需要处理的内容…")  # 没有输入时提示用户如何开始
        self.input.setAccessibleName(tr("消息输入框"))
        card_layout.addWidget(self.input)  # 将文本框放在卡片上方

        row = QHBoxLayout()  # 让目录、权限、模型和发送按钮并排排列
        row.setSpacing(8)  # 各按钮之间留出固定间隔
        self.attach_btn = ComposerButton("Attach", "添加文件和文件夹")
        self.attach_btn.clicked.connect(self._attachment_menu)
        row.addWidget(self.attach_btn)

        self.perm_btn = QPushButton()  # 权限按钮的文字稍后按当前设置填入
        self.perm_btn.setObjectName("Permission")  # 使用权限切换按钮的样式
        self.perm_btn.setCursor(Qt.PointingHandCursor)  # 提示用户可以展开更多选项
        self.perm_btn.clicked.connect(self._permission_menu)  # 点击时切换文件写入前是否询问
        row.addWidget(self.perm_btn)  # 让权限按钮紧挨工作目录入口
        row.addStretch(1)  # 将模型与发送操作推到右侧

        self.model_button = QPushButton()  # 创建显示当前模型的按钮
        self.model_button.setObjectName("ModelButton")  # 使用模型选择专用样式
        self.model_button.setCursor(Qt.PointingHandCursor)  # 悬停时显示手形
        self.model_button.setIconSize(QSize(18, 18))  # 限制模型厂商图标的显示大小
        self.model_button.clicked.connect(self._toggle_model_popup)  # 点击时展开或收起模型清单
        self._populate_models()  # 按当前授权和个人密钥选择可用模型
        row.addWidget(self.model_button)  # 把当前模型入口放在发送按钮旁

        self.send_btn = ComposerButton("Send", "发送消息")  # 用上箭头表示发送消息
        self.send_btn.clicked.connect(self._send)  # 点击后执行消息发送流程
        row.addWidget(self.send_btn)  # 将发送按钮放在操作栏末端

        self.stop_btn = ComposerButton("Stop", "停止生成")  # 创建生成中使用的停止按钮
        self.stop_btn.setEnabled(False)  # 没有任务时先禁用停止操作
        self.stop_btn.setVisible(False)  # 空闲时只显示发送按钮
        self.stop_btn.clicked.connect(self._stop)  # 点击时请求中断当前回复
        row.addWidget(self.stop_btn)  # 与发送按钮轮流占用同一位置
        card_layout.addLayout(row)  # 将整行操作放到输入框下方
        bottom_layout.addWidget(input_card)  # 把完整输入卡片放进底部区域

        hint = QLabel("内容由 AI 生成，请核实重要信息")  # 提醒用户核实重要的生成内容
        hint.setObjectName("FooterHint")  # 使用不抢眼的页脚样式
        hint.setAlignment(Qt.AlignCenter)  # 将提示文字居中
        bottom_layout.addSpacing(6)
        bottom_layout.addWidget(hint)  # 放在输入卡片下方
        layout.addWidget(bottom)  # 把输入区放到聊天区底部

        self.input.installEventFilter(self)  # 让主窗口处理输入框里的发送快捷键
        self.promo.installEventFilter(self)
        self._update_perm_button()  # 显示当前文件写入权限
        return main  # 返回完整的右侧工作区

    def resizeEvent(self, event):  # 窗口尺寸变化时同步调整浮层位置
        super().resizeEvent(event)  # 先完成窗口自身的布局调整
        self._constrain_splitter()  # 检查侧栏是否占用了过多宽度
        if hasattr(self, "overlay") and self.overlay.isVisible():  # 弹层正在显示时
            self.overlay.setGeometry(self.centralWidget().rect())  # 让遮罩继续盖满工作区
        if hasattr(self, "toast") and self.toast.isVisible():  # 如果屏幕上还有短提示
            self._position_toast()  # 重新把提示移到合适位置
        if hasattr(self, "user_menu") and self.user_menu.isVisible():  # 用户菜单还开着时
            self._hide_user_menu()  # 先收起它，避免偏离账号入口
        if getattr(self, "model_popup", None) is not None and self.model_popup.isVisible():  # 模型列表也可能在缩放前已经打开
            self._hide_model_popup()  # 关闭列表，下一次再按新位置展开

    def _toast(self, text: str, milliseconds: int = 2600):  # 临时显示一条会自动消失的消息
        self.toast.setText(tr(text))
        self.toast.adjustSize()  # 让提示框刚好容纳文字
        self._position_toast()  # 按窗口当前大小计算位置
        self.toast.show()  # 显示提示框
        self.toast.raise_()  # 避免被普通控件盖住
        QTimer.singleShot(milliseconds, self.toast.hide)  # 经过指定时间后自动隐藏

    def _position_toast(self):  # 将短提示放在工作区下方的中间位置
        if not hasattr(self, "toast"):  # 初次布局时提示框可能尚未创建
            return  # 等控件准备好再定位
        area = self.centralWidget().rect()  # 读取主工作区的可用范围
        self.toast.move((area.width() - self.toast.width()) // 2,  # 用左右剩余宽度的一半实现居中
                        max(70, area.height() - 132))  # 通常离底部 132 像素，小窗口还要避开顶栏

    def eventFilter(self, obj, event):  # 拦截输入区的回车操作
        from PyQt5.QtCore import QEvent  # 使用 Qt 定义的按键事件类型
        if obj is self.promo and event.type() in (QEvent.Resize, QEvent.LayoutRequest):
            # 大字号或窄侧栏时，把尾号移到下一行，避免截断。
            needed = self.promo_value.sizeHint().width() + self.promo_tail.sizeHint().width() + 4
            narrow = needed > self.promo.layout().contentsRect().width()
            self.promo_values.setDirection(QHBoxLayout.TopToBottom if narrow else QHBoxLayout.LeftToRight)
        if obj is self.input and event.type() == QEvent.KeyPress:  # 只处理来自消息输入框的按键
            if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (  # 普通回车和小键盘回车都可以发送
                event.modifiers() & Qt.ShiftModifier):  # 同时按住 Shift 时保留换行功能
                self._send()  # 发送输入框里的消息
                return True  # 表示这个按键已处理，不再插入换行
        return super().eventFilter(obj, event)  # 其他操作仍按控件默认方式响应

    # ------------------------------------------------------------------
    # 模型
    # ------------------------------------------------------------------
    def _card_available(self, provider: str) -> bool:  # 判断当前授权能否使用指定厂商的模型
        """卡密只覆盖服务端已配置的厂商，最终由发送前校验决定。"""  # 这里只决定界面显示，服务端还会在发送时核对
        return (self.license.get("status") == "active"  # 先确认卡密处于生效状态
                and provider in self.license.get("card_providers", []))  # 再确认这家厂商包含在授权清单内

    def _model_available(self, model_id: str) -> bool:  # 判断模型是否至少有一种使用方式
        provider = provider_of(model_id)  # 先由模型名找出服务商
        if keystore.get_key(provider):  # 如果已经配置了这家厂商的密钥
            return True  # 就有个人密钥线路可用
        return self._card_available(provider)  # 否则看卡密是否覆盖这家厂商

    def _populate_models(self):  # 根据当前密钥和授权更新模型选择
        keys = keystore.load_keys()  # 一次读出各家服务商的本地密钥
        available = []  # 收集这次可以直接使用的模型
        for item in MODEL_CATALOG:  # 沿用模型清单中的原有顺序
            provider = item["provider"]  # 核对每个模型对应的厂商
            if keys.get(provider) or self._card_available(provider):  # 个人密钥或卡密有一种可用即可
                available.append(item["id"])  # 保存可用模型的标识
        if self.model not in available:  # 如果上次的选择已经不可用
            self.model = available[0] if available else MODEL_CATALOG[0]["id"]  # 优先选首个可用模型，都不可用时仍显示清单首项
        self._update_model_button()  # 同步按钮上的名称和图标
        self._refresh_route_label()  # 同时更新当前会使用的线路说明

    def _update_model_button(self):  # 将当前模型名称和厂商图标显示到按钮上
        item = next((m for m in MODEL_CATALOG if m["id"] == self.model), MODEL_CATALOG[0])  # 找不到当前模型时先展示清单第一项
        label = item["label"]  # 取模型给用户看的名称
        if not self._model_available(self.model):  # 如果两种使用渠道都不可用
            label += tr("（需 Key）")
        self.model_button.setText(f" {label}   ∧")  # 在模型名旁画出可展开的箭头
        self.model_button.setIcon(QIcon(_provider_pixmap(item["provider"], 18, self.theme)))  # 取适合当前主题的厂商小图标

    def _select_model(self, model_id: str):  # 处理用户在列表里选择的模型
        self._hide_model_popup()  # 选完先收起模型清单
        if not self._model_available(model_id):  # 再次确认这款模型当前能使用
            self.overlay.open_message(  # 没有可用线路时弹出说明
                tr("该模型不可用"),
                ("Enter the {} API key in Models and keys." if english() else
                 "请先在「模型与密钥」中填写 {} 的 API Key。").format(tr(PROVIDER_LABELS.get(provider_of(model_id), ""))))
            return  # 保留原先选择的模型
        if model_id == self.model:  # 选择与当前模型相同时
            return  # 不用重复写配置
        self.model = model_id  # 更新本次对话所用模型
        self.settings["last_model"] = model_id  # 记录下次打开时的默认选择
        settings.save(self.settings)  # 将新模型保存到本机
        self._update_model_button()  # 更新按钮文字与图标
        self._refresh_route_label()  # 刷新卡密或个人密钥线路说明
        item = next((m for m in MODEL_CATALOG if m["id"] == model_id), None)  # 取出所选模型的显示资料
        if item:  # 清单里确实有这一项时
            self._toast(f"已切换模型：{item['label']}")  # 用短提示显示切换后的模型名称

    def _toggle_model_popup(self):  # 在输入框上方展开或收起模型列表
        if self.model_popup is not None and self.model_popup.isVisible():  # 如果当前已有打开的列表
            self._hide_model_popup()  # 再次点击就关闭它
            return  # 结束本次切换操作
        self._hide_user_menu()  # 避免账号菜单和模型列表同时显示
        self._build_model_popup()  # 按最新的授权和密钥重新生成选项
        parent = self.centralWidget()  # 后续位置相对于工作区计算
        popup = self.model_popup  # 取刚刚创建的列表窗口
        width = min(440, parent.width() - 40)  # 限制列表宽度，窄窗口两侧仍要留白
        popup.setFixedWidth(width)  # 先设定宽度再测量内容
        popup.adjustSize()  # 让所有模型行完成布局
        height = popup.sizeHint().height()  # 取出显示完整列表所需的高度
        point = self.model_button.mapTo(parent, QPoint(0, 0))  # 将模型按钮的位置转换为工作区坐标
        x = point.x() + self.model_button.width() - width  # 让列表右边缘与按钮右边缘对齐
        x = max(8, min(x, parent.width() - width - 8))  # 左右各留至少八像素空白
        y = max(8, point.y() - height - 8)  # 放在模型按钮上方，避免贴住窗口顶边
        self.model_catcher.setGeometry(parent.rect())  # 让透明层覆盖菜单以外的工作区
        self.model_catcher.show()  # 开始接收菜单外的点击
        self.model_catcher.raise_()  # 让这层先盖住下方的输入控件
        popup.setGeometry(x, y, width, height)  # 设置模型列表的最终位置和尺寸
        popup.show()  # 显示列表内容
        popup.raise_()  # 把列表放在透明点击层上方

    def _build_model_popup(self):  # 用当前模型清单重新创建弹出列表
        if self.model_popup is not None:  # 以前打开过列表时
            self.model_popup.deleteLater()  # 让 Qt 稍后释放旧列表
            self.model_popup = None  # 清掉旧控件引用
        parent = self.centralWidget()  # 获取承载列表的主工作区
        popup = QFrame(parent)  # 创建新的列表外框
        popup.setObjectName("ModelPopup")  # 对应样式表里的模型弹窗规则
        layout = QVBoxLayout(popup)  # 一个模型占一行
        layout.setContentsMargins(7, 7, 7, 7)  # 让模型行和弹窗边框稍微隔开
        layout.setSpacing(2)  # 保持清单行距紧凑

        keys = keystore.load_keys()  # 读一次本机密钥供所有选项判断
        for index, item in enumerate(MODEL_CATALOG):  # 遍历模型并记住当前行号
            provider = item["provider"]  # 取当前模型对应的厂商
            has_key = bool(keys.get(provider))  # 检查这家厂商有无个人密钥
            available = has_key or self._card_available(provider)  # 卡密能覆盖时同样允许使用
            badge = ""  # 一般选项先不加角标
            badge_color = "#0f766e"  # 普通角标使用绿色
            if self._card_available(provider):  # 这款模型支持卡密时
                badge = tr("卡密")
            elif not available:
                badge = tr("需 Key")
                badge_color = "#b91c1c"  # 使用红色提醒还缺少配置
            elif item.get("default"):  # 有密钥且该项是默认模型时
                badge = tr("默认")
            row = ModelRow(item["id"], item["label"], provider,
                           tr(PROVIDER_LABELS.get(provider, provider)), badge,
                           badge_color, item["id"] == self.model, available, self.theme)  # 同时传入颜色、选中状态、可用性和主题
            row.clicked.connect(self._select_model)  # 点击这一行时切换模型
            layout.addWidget(row)  # 把模型行按清单顺序放进弹窗
            if index < len(MODEL_CATALOG) - 1:  # 最后一项下面不再留额外分隔
                line = QFrame()  # 在两项之间创建窄条
                line.setFixedHeight(1)  # 只占一像素高度
                line.setStyleSheet("background:transparent;")  # 不绘制实线，只留间隔
                layout.addWidget(line)  # 把间隔放到下一行之前

        footer = QPushButton(tr("✎   配置自定义模型"))
        footer.setObjectName("ModelFooter")  # 使用模型列表底部按钮样式
        footer.setCursor(Qt.PointingHandCursor)  # 鼠标移上时变成手形
        footer.clicked.connect(self._open_settings_from_popup)  # 点击后从模型列表进入设置
        layout.addWidget(footer)  # 将配置入口排在所有模型之后
        self.model_popup = popup  # 保存新列表，便于定位和收起

    def _open_settings_from_popup(self):  # 从模型弹窗进入设置面板
        self._hide_model_popup()  # 先把列表和点击捕获层收起
        self._open_settings("keys")

    def _hide_model_popup(self):  # 收起弹窗并恢复正常点击
        if self.model_popup is not None:  # 有已创建的模型列表时
            self.model_popup.hide()  # 让用户看不到该列表
        if hasattr(self, "model_catcher"):  # 检查接收外部点击的控件是否存在
            self.model_catcher.hide()  # 隐藏这层，避免遮住原有控件

    def _refresh_route_label(self):  # 在输入框上方说明当前模型使用的线路
        if not hasattr(self, "route_label"):  # 界面尚未建好时可能没有这行文字
            return  # 此时无需刷新
        if self._card_available(provider_of(self.model)):  # 当前模型的服务商受卡密覆盖时
            self.route_label.setText(  # 优先显示卡密信息
                ("Pass" if english() else "卡密线路") + " · " +
                tr(f"剩余 {self.license.get('days_left', 0)} 天") + " · " +
                tr(PROVIDER_LABELS.get(provider_of(self.model), "")))
        else:
            provider = tr(PROVIDER_LABELS.get(provider_of(self.model), ""))
            has_key = bool(keystore.get_key(provider_of(self.model)))  # 检查本机是否已为它保存密钥
            self.route_label.setText(  # 改为展示个人密钥的使用状态
                ("API key" if english() else "API Key 线路") + f" · {provider} · " +
                tr("已配置 Key" if has_key else "未配置 Key"))

    # ------------------------------------------------------------------
    # 会话
    # ------------------------------------------------------------------
    def _populate_sidebar(self, items=None):
        if items is not None:
            self.summaries = items
        self.settings["projects"] = project_paths(self.settings, self.summaries)
        self.session_list.populate(self.settings, self.summaries,
                                   self.session["id"] if self.session else None,
                                   self.theme, max(self.scale, self.ui_scale), _relative_date)

    def _save_folds(self, paths):
        self.settings["collapsed_projects"] = paths
        settings.save(self.settings)

    def _reload_session_list(self, select_id=None):
        items = sessions.list_sessions()
        keep = select_id or (self.session or {}).get("id")
        if items:
            sid = keep if any(i["id"] == keep for i in items) else items[0]["id"]
            self._select_session(sid)
        else:  # 一条历史记录也没有时
            self.session = None  # 清掉之前保存的会话引用
            self.top_title.setText(tr("新对话"))
            self.chat.clear()
            self._refresh_context()
        self._populate_sidebar(items)

    def _select_session(self, sid):
        if self.worker:
            return
        data = sessions.load(sid)  # 按编号打开对应的本地会话
        if not data:  # 没有读到有效内容时
            return  # 不覆盖当前会话
        data["id"] = sid
        if not self.session or self.session["id"] != sid:
            self.attachments.clear()
            self.input.clear()
        if data.get("model"):  # 旧会话曾保存过模型名称时
            data["model"] = canonical_model(data["model"])  # 把旧版名称转换成当前的标准名称
        self.session = data  # 把读到的会话设为当前会话
        self.top_title.setText(chat_title(data))
        self._refresh_context()
        self._render_history()  # 按保存的发言顺序重绘历史消息
        if data.get("model") and data["model"] != self.model:  # 会话记录的模型和当前选择不一致时
            if data["model"] in {m["id"] for m in MODEL_CATALOG} and \
                    self._model_available(data["model"]):  # 再核对用户是否有对应的密钥或授权
                self.model = data["model"]  # 符合条件才切回原先用的模型
                self._update_model_button()  # 同步更新输入区的模型按钮

    # 从已保存消息重新构建聊天视图。
    def _render_history(self):  # 把磁盘里的历史消息重新放到聊天区
        self.chat.clear()  # 先清空上一个会话的显示内容
        for msg in self.session.get("messages", []):  # 按会话中的原有顺序读取消息
            role = msg.get("role")  # 区分用户、助手和工具
            content = msg.get("content") or ""  # 缺失或空的正文统一当空串处理
            if role == "user":  # 用户自己发出的内容
                self.chat.add_user(content, msg.get("attachments", ()), render=False)
            elif role == "assistant" and content:  # 助手可能只调用了工具，没有文字回复
                self.chat.blocks.append(("assistant", content))  # 只显示包含正文的助手消息
            elif role == "tool":  # 工具执行结果需要单独排版
                text = content if len(content) < 400 else content[:400] + "…"  # 较长的结果只展示前四百个字符和省略号
                self.chat.blocks.append(("tool", ("Tool output\n" if english() else "工具结果\n") + text))
        self.chat.render()  # 所有消息准备好后一次刷新

    def _new_session(self, checked=False, *, directory=""):
        if self.worker:
            self._toast(tr("当前任务还在运行，请先停止或等待完成"))
            return
        self.attachments.clear()
        self.input.clear()
        self.session = sessions.new_session(self.model, directory)
        sessions.save(self.session)
        self._reload_session_list(self.session["id"])
        self.input.setFocus()  # 让用户可以直接开始输入

    def _session_menu(self, pos):  # 右键点击历史记录时显示会话操作
        item = self.session_list.itemAt(pos)  # 找出鼠标所在的列表项
        if not item or self.worker:  # 点在空白区域或任务正在执行时
            return  # 不弹出删除入口
        sid = item.data(Qt.UserRole)
        data = sessions.load(sid) if sid else None
        if not data:
            return
        root = sessions.workdir(data)
        menu = RoundedMenu(self, self.theme)
        pin = menu.option("pin", tr("取消置顶") if data.get("pinned") else tr("置顶"))
        rename = menu.option("edit", tr("重命名"))
        copy = menu.submenu("copy", tr("复制"))
        copy_path = copy.option("folder", tr("复制工作目录"))
        copy_path.setEnabled(bool(root))
        copy_chat = copy.option("chats", tr("复制聊天内容"))
        menu.addSeparator()
        delete = menu.option("delete", tr("删除"), "danger")
        action = menu.exec_(self.session_list.viewport().mapToGlobal(pos))
        menu.deleteLater()

        def update(**changes):
            data.update(changes)
            sessions.save(data, touch=False)
            if self.session and self.session["id"] == sid:
                self.session.update(changes)
                self.top_title.setText(chat_title(self.session))
            self._populate_sidebar(sessions.list_sessions())

        if action == pin:
            update(pinned=not data.get("pinned"))
        elif action == rename:
            form = NameForm(self.theme, tr("重命名对话"), chat_title(data))
            def save_name(name, _path):
                update(title=name, renamed=True)
                self.overlay.close_overlay()
            form.submitted.connect(save_name)
            self.overlay.open_form(form)
        elif action == copy_path and root:
            self._copy_path(root)
        elif action == copy_chat:
            self._copy_conversation(data)
        elif action == delete:
            def do_delete():
                sessions.delete(sid)
                if self.session and self.session["id"] == sid:
                    self.attachments.clear()
                    self.input.clear()
                    self.session = None
                    self._reload_session_list()
                else:
                    self._populate_sidebar(sessions.list_sessions())
                self._toast(tr("对话已删除"))
            self.overlay.open_message(
                tr("删除对话"), tr("确定删除这条本地对话记录？此操作不可撤销。"),
                [(tr("取消"), None, False), (tr("删除"), do_delete, True)], kind="error")

    # ------------------------------------------------------------------
    # 发送
    # ------------------------------------------------------------------
    # 整理当前模型、工作目录和用户输入，启动后台 Agent 任务。
    def _send(self):  # 检查账号和模型线路，再提交用户消息
        if self._session_error or self.worker:  # 登录已经失效或已有任务在执行时
            return  # 不重复发送请求
        text = self.input.toPlainText().strip()  # 取得输入框里的纯文本，去掉首尾空白
        if not text and not self.attachments.items:
            return
        root = sessions.workdir(self.session or {})
        if root and not Path(root).is_dir():
            self._toast(tr("工作目录不可用，请重新选择目录或切回对话模式"))
            return
        try:
            attachments = self.attachments.prepare(root)
        except ValueError as exc:
            self._toast(str(exc))
            return  # 忽略这次发送
        try:  # 先让服务端确认模型线路能否使用
            preflight = self.api.preflight(self.model, bool(keystore.get_key(provider_of(self.model))))  # 只说明本机有没有密钥，不在预检里提交密钥内容
        except Exception as exc:  # ApiError / network  # 在这里处理接口拒绝和网络故障
            message = getattr(exc, "message", str(exc))  # 优先使用服务端给出的错误说明
            if getattr(exc, "code", None) in {"banned", "disabled", "session_revoked", "unauthorized"}:  # 判断是否因账号受限或原登录已被撤销
                self._end_session(message)  # 通知用户本次登录已失效
                return  # 不再继续创建模型任务
            self.overlay.open_message(tr("无法开始任务"), message, kind="error")
            self._refresh_license_from_server()  # 重新获取授权，避免继续显示过期的线路信息
            return  # 暂时保留输入内容，等用户重试

        expected_card = self._card_available(provider_of(self.model))  # 记下用户发送前看到的是否为卡密线路
        self.license = preflight.get("license", self.license)  # 用预检返回的最新授权更新本地状态
        self._refresh_license_labels()  # 同步侧栏和账号菜单里的提示
        self._update_model_button()  # 授权变了也要刷新当前模型的可用状态
        route = preflight.get("route", "api_key")  # 采用服务端选定的线路，默认使用个人密钥
        if expected_card and route == "api_key":  # 原本期望走卡密，却切到个人密钥时
            self.overlay.open_message(tr("卡密线路已不可用"), tr("本次未发送。再次发送将使用个人 API Key。"))
            return  # 等用户再次确认发送
        api_key = keystore.get_key(provider_of(self.model)) if route == "api_key" else ""  # 只有使用个人线路时才把对应密钥交给任务

        if self.session is None:  # 如果用户还没有创建会话
            self.session = sessions.new_session(self.model)  # 用当前选中的模型新建一条
            sessions.save(self.session)  # 先将这条会话写入本地
        if not self.session.get("messages") and not self.session.get("renamed"):
            self.session["title"] = sessions.title_from(text or attachments[0]["name"])
            self.top_title.setText(chat_title(self.session))
        self.session["model"] = self.model  # 记住本轮实际使用的模型

        self.input.clear()  # 发送条件已满足，可以清空输入框
        self.chat.add_user(text, attachments)
        self.attachments.clear()
        self.chat.start_assistant()  # 为接下来分段到达的回复留出位置

        self.worker = AgentWorker(  # 准备一项后台对话任务
            self.api, self.session, text, self.model, route, api_key,  # 传入接口、会话、问题、模型及本次使用的线路和密钥
            root or None, bool(root and self.settings.get("auto_approve_writes")),
            attachments=attachments,
        )  # 任务参数已就绪，先接好界面信号
        self.worker.text.connect(self.chat.append_assistant)  # 模型逐段返回文字时追加到当前回复
        self.worker.tool_call.connect(self._on_tool_call)  # 开始调用工具时显示操作说明
        self.worker.tool_result.connect(self._on_tool_result)  # 工具完成后展示结果和成功状态
        self.worker.error.connect(self._on_agent_error)  # 出错时把原因显示在聊天区
        self.worker.confirm_needed.connect(self._on_confirm)  # 需要用户确认时弹出授权提示
        self.worker.finished.connect(self._on_finished)  # 任务结束后恢复可操作状态
        self.worker.start()  # 启动工作线程
        self._set_busy(True)  # 把发送按钮换成停止按钮

    def _on_tool_call(self, description: str):  # 在聊天区展示工具即将执行的操作
        self.chat.add_tool(f"● {description}")  # 用圆点标记刚开始的工具步骤

    def _on_tool_result(self, result: str, ok: bool):  # 展示一次工具调用的最终结果
        prefix = "✓" if ok else "✗"  # 用对勾或叉号标出是否成功
        self.chat.add_tool(f"{prefix} {result}")  # 把结果放进工具专用的显示区域

    # 把后台文件写入请求交给用户确认，并回传选择。
    def _on_confirm(self, request_id: int, message: str):  # 让用户决定是否允许这一次工具操作
        if self._session_error:  # 账号已经不能继续使用时
            return  # 不再显示新的操作确认
        worker = self.sender()  # 取得发出这次确认请求的工作线程
        if worker is not self.worker:  # 如果信号来自已经结束的旧任务
            return  # 忽略它，避免把回答送给新任务

        def resolve(approved: bool):  # 把允许或拒绝传回正在等待的任务
            if worker and worker is self.worker:  # 用户点击之前，原任务可能已经结束
                worker.resolve_confirm(request_id, approved)  # 只回答编号匹配的这一条请求
            self._toast(tr("已允许本次操作") if approved else tr("已拒绝本次操作"))

        self.overlay.open_message(  # 用弹层显示实际操作内容
            tr("确认执行命令") if message.startswith(("运行目录", "Working directory")) else tr("确认文件修改"), message,
            [(tr("拒绝"), lambda: resolve(False), False), (tr("允许"), lambda: resolve(True), True)])

    def _on_agent_error(self, message: str):  # 处理当前对话任务返回的错误
        self.chat.finish_assistant()  # 结束这一段尚未写完的助手回复
        if self.worker and any(i["kind"] == "image" for i in self.worker.attachments or ()):
            message += ("\nCheck image support for this model and provider. Click the image to copy it and retry."
                        if english() else "\n请确认所选模型和线路支持图片输入，点击对话中的图片可复制后重试。")
        self.chat.add_error(tr(message))
        if "卡密" in message:  # 错误与卡密使用有关时
            self._refresh_license_from_server()  # 查询服务器，更新卡密显示状态

    def _on_finished(self):  # 对话任务执行完毕后的界面收尾
        if self._session_error:  # 检查等待期间是否发生登录失效
            self.worker = None  # 先释放已经结束的工作线程引用
            self.session_ended.emit(self._session_error)  # 把失效原因通知给外层登录流程
            return  # 这种情况不能恢复发送功能
        self.chat.finish_assistant()  # 关闭本轮助手消息的追加位置
        self._set_busy(False)  # 重新允许发送和切换会话
        self.worker = None  # 清掉已经结束的任务引用
        if self.session:  # 当前仍有打开的会话时
            error = self.chat.blocks[-1] if self.chat.blocks and self.chat.blocks[-1][0] == "error" else None
            self._reload_session_list(select_id=self.session["id"])
            if error:
                self.chat.add_error(error[1])

    def _stop(self):  # 请后台结束正在生成的回复
        if self.worker:  # 确实存在运行中的任务时
            self.worker.stop()  # 向工作线程发送停止请求
            self.chat.add_tool(tr("已请求停止，等待模型响应结束…"))
            self.stop_btn.setEnabled(False)  # 避免重复请求停止

    # 任务运行期间同步输入区与停止按钮状态。
    def _set_busy(self, busy: bool):  # 按任务是否运行切换输入区和侧栏状态
        self.send_btn.setEnabled(not busy)  # 空闲时允许发消息
        self.send_btn.setVisible(not busy)  # 运行中隐藏发送按钮
        self.stop_btn.setEnabled(busy)  # 只在任务运行时允许停止
        self.stop_btn.setVisible(busy)  # 停止按钮与发送按钮轮流显示
        self.model_button.setEnabled(not busy)  # 运行中不允许临时更换模型
        for button in (self.add_workdir_btn, self.chat_mode_btn, self.work_mode_btn, self.project_btn):
            button.setEnabled(not busy)
        self.session_list.setEnabled(not busy)
        self.route_label.setText(tr("正在处理…") if busy else self.route_label.text())
        if not busy:  # 这一轮任务已结束时
            self._refresh_route_label()  # 重新显示当前可用线路

    # ------------------------------------------------------------------
    # 操作
    # ------------------------------------------------------------------
    def _copy_conversation(self, data=None):
        data = data if isinstance(data, dict) else self.session
        lines = []
        for msg in (data or {}).get("messages", []):
            if msg.get("role") == "user":
                lines.append(tr("我：") + _user_caption(msg.get("content", ""), msg.get("attachments", ())))
            elif msg.get("role") == "assistant" and msg.get("content"):  # 只取助手有正文的回复，跳过工具调用
                lines.append(f"Agent：{msg.get('content')}")  # 在回复前标明是助手发言
        if not lines:
            self._toast(tr("这条对话还没有内容"))
            return
        QApplication.clipboard().setText("\n\n".join(lines))
        self._toast(tr("已复制聊天内容"))

    def _copy_path(self, path):
        QApplication.clipboard().setText(path)
        self._toast(tr("已复制工作目录"))

    def _attachment_menu(self):
        menu = RoundedMenu(self, self.theme)
        menu.addAction(tr("添加")).setEnabled(False)
        files = menu.option("file", tr("添加文件"))
        folder = menu.option("folderplus", tr("添加文件夹"))
        pos = self.attach_btn.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 6))
        action = menu.exec_(pos)
        root = sessions.workdir(self.session or {}) or str(Path.home())
        if action == files:
            paths, _ = QFileDialog.getOpenFileNames(self, tr("添加文件"), root)
            self.attachments.add_paths(paths)
        elif action == folder:
            path = QFileDialog.getExistingDirectory(self, tr("添加文件夹"), root)
            if path:
                self.attachments.add_paths([path])
        menu.deleteLater()
        self.input.setFocus()

    def _refresh_context(self):
        root = sessions.workdir(self.session or {})
        self.chat_mode_btn.setChecked(not root)
        self.work_mode_btn.setChecked(bool(root))
        self.perm_btn.setVisible(bool(root))
        self.input.setAccessibleName(tr("消息输入框"))
        self.input.setPlaceholderText(tr("描述任务，或粘贴需要处理的内容…") if root else tr("随意输入，或粘贴图片…"))
        name = project_name(self.settings, root) if root else tr("选择目录")
        short = self.project_btn.fontMetrics().elidedText(name, Qt.ElideMiddle, 135)
        self.project_btn.setText(short.replace("&", "&&"))
        self.project_btn.setToolTip(root or tr("选择工作目录并进入工作模式"))
        self.chat.work_mode = bool(root)
        if not self.chat.blocks:
            self.chat.render()

    def _enter_work(self):
        self._refresh_context()
        if sessions.workdir(self.session or {}):
            return
        previous = (self.session or {}).get("working_dir")
        if previous and Path(previous).is_dir():
            self._set_context(previous)
        else:
            self._workdir_menu()

    def _set_context(self, path):
        if self.worker:
            return
        if path:
            if not Path(path).is_absolute() or not Path(path).is_dir():
                self._toast(tr("目录不存在，请重新选择"))
                return
            path = str(Path(path))
            self._remember_project(path)
        if not self.session:
            if not path:
                self._refresh_context()
                return
            self.session = sessions.new_session(self.model, path)
        self.session["mode"] = "work" if path else "chat"
        if path:
            self.session["working_dir"] = path
        sessions.save(self.session, touch=False)
        self._refresh_context()
        self._populate_sidebar(sessions.list_sessions())
        self.session_list.scrollToItem(self.session_list.currentItem())
        self.input.setFocus()

    def _remember_project(self, path):
        paths = project_paths(self.settings, self.summaries)
        self.settings["projects"] = [path] + [p for p in paths if Path(p) != Path(path)]
        self.settings["working_dir"] = path
        self.settings["collapsed_projects"] = [p for p in self.settings.get("collapsed_projects", [])
                                                 if Path(p) != Path(path)]
        settings.save(self.settings)

    def _create_project(self, checked=False, *, bind=False):
        if self.worker:
            return
        form = NameForm(self.theme, tr("创建项目"), project=True)
        def created(name, path):
            self.overlay.close_overlay()
            path = str(Path(path))
            self.settings.setdefault("project_names", {})[path] = name
            if bind or not self.session or not self.session.get("messages"):
                self._set_context(path)
            else:
                self._remember_project(path)
                self._new_session(directory=path)
        form.submitted.connect(created)
        self.overlay.open_form(form)

    def _project_menu(self, path, pos):
        if self.worker:
            return
        menu = RoundedMenu(self, self.theme)
        new = menu.option("new", tr("在此新建对话"))
        copy = menu.option("copy", tr("复制工作目录"))
        show = menu.option("open", tr("在资源管理器中打开"))
        action = menu.exec_(pos)
        menu.deleteLater()
        if action == copy:
            self._copy_path(path)
        elif action == show:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        elif action == new:
            self._remember_project(path)
            self._new_session(directory=path)

    def _choose_workdir(self):  # 变更助手后续处理文件的工作目录
        if self.worker:
            self._toast(tr("任务结束后再切换工作目录"))
            return
        path = QFileDialog.getExistingDirectory(
            self, tr("选择工作目录"), self.settings.get("working_dir", str(Path.home())))
        if path:
            self._set_context(path)

    def _workdir_menu(self):
        if self.worker:
            return
        menu = RoundedMenu(self, self.theme)
        menu.addAction(tr("此电脑")).setEnabled(False)
        paths = project_paths(self.settings, self.summaries)
        for path in paths:
            name = project_name(self.settings, path)
            text = menu.fontMetrics().elidedText(name, Qt.ElideMiddle, 250)
            item = menu.option("folder", text.replace("&", "&&"))
            item.setToolTip(path)
            item.setData(path)
        menu.setToolTipsVisible(True)
        if paths:
            menu.addSeparator()
        choose = menu.option("open", tr("选择已有文件夹…"))
        new = menu.option("folderplus", tr("创建项目…"))
        point = self.project_btn.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 5))
        action = menu.exec_(point)
        menu.deleteLater()
        if action == choose:
            self._choose_workdir()
        elif action == new:
            self._create_project(bind=True)
        elif action and action.data():
            self._set_context(action.data())

    def _open_talk_dir(self):  # 打开存放本地会话记录的位置
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(talk_dir())))  # 取得会话目录后按本地文件夹打开

    def _show_assistant_info(self):  # 展示助理可以做哪些事
        self.overlay.open_message(  # 用主窗口内的提示框说明操作方法
            tr("助理 BETA"),
            tr("对话模式只使用聊天内容和你添加的附件。选定目录后进入工作模式，"
            "可以读取和修改项目文件。运行测试、构建或 Git 命令时，每次都需要你的确认。"))

    def _permission_menu(self):  # 点击权限按钮时在两种文件写入模式间切换
        auto = not bool(self.settings.get("auto_approve_writes"))  # 将当前自动批准状态取反
        self.settings["auto_approve_writes"] = auto  # 更新文件工具使用的权限选项
        settings.save(self.settings)  # 保存刚才的授权偏好
        self._update_perm_button()  # 让按钮文字反映新的状态
        self._toast(tr("已切换为自动批准写入") if auto else tr("已切换为写文件前确认"))

    def _update_perm_button(self):  # 按当前文件权限刷新按钮和悬停说明
        auto = bool(self.settings.get("auto_approve_writes"))  # 读取是否已开启自动批准
        self.perm_btn.setText(tr("自动批准") if auto else tr("默认权限"))
        self.perm_btn.setToolTip(tr("切换为写入前确认") if auto else tr("切换为自动批准写入"))

    # ------------------------------------------------------------------
    # 授权 & 设置
    # ------------------------------------------------------------------
    def _refresh_license_labels(self):  # 同步更新卡密提醒、侧栏和账号菜单
        status = self.license.get("status")  # 取出服务端给出的当前授权状态
        if hasattr(self, "card_warning"):  # 输入区的卡密提示控件已创建时
            self.card_warning.setText(tr(self.license.get("message", "卡密已被封禁")) if status == "banned" else "")
            self.card_warning.setVisible(status == "banned")  # 只有卡密被封时才显示这条提醒
        if status == "banned":  # 卡密处于封禁状态时
            value = tr("卡密已被封禁")
            sub = tr("可使用个人 API Key")
        elif status == "active":
            value = tr(f"剩余 {self.license.get('days_left', 0)} 天")
            sub = tr("卡密有效 · 到期 ") + str(self.license.get("expires_at", ""))
        elif status == "expired":
            value = tr("卡密已过期")
            sub = tr("可使用个人 API Key 或续费")
        else:
            value = tr("未绑定卡密")
            sub = tr("使用自己的 API Key")
        self.promo_value.setText(value)
        tail = masked_card_tail(self.license)
        self.promo_tail.setText(tail)
        self.promo_tail.setVisible(bool(tail))
        self.promo_tail.setAccessibleName(tr("卡密尾号 ") + tail)
        self.promo_sub.setText(("Expires " if english() else "到期 ") + str(self.license["expires_at"])
                               if status == "active" and self.license.get("expires_at") else sub)
        self.promo_sub.setToolTip(sub)
        if hasattr(self, "menu_plan_value"):
            self.menu_plan_title.setText(tr("卡密与授权") + (f"  ·  {tail}" if tail else ""))
            self.menu_plan_value.setText(value)  # 也更新菜单里的套餐状态
            self.menu_plan_sub.setText(sub)  # 让两处补充说明保持一致
        self._refresh_route_label()  # 按最新授权更新输入框上方的线路文字

    def _open_license_page(self):  # 从客户端进入网页账号和授权管理
        self._open_settings("license")

    def _refresh_license_from_server(self):  # 从服务端重新查询当前账号的授权
        try:  # 这次刷新失败不应中断当前界面操作
            self._update_license(self.api.license())
        except Exception:  # 如果这次查询或刷新没能完成
            pass  # 暂不额外弹出错误提示

    def _check_expiry_notice(self):  # 登录后按卡密期限提醒用户
        if self.license.get("status") == "active" and self.license.get("expiring_soon"):  # 授权有效但服务端提示快要过期时
            self.overlay.open_message(  # 弹出剩余时间提示
                tr("卡密即将到期"),
                (f"Your pass expires on {self.license.get('expires_at')}. Contact support to renew."
                 if english() else f"你的卡密将在 {self.license.get('expires_at')} 到期，仅剩 "
                f"{self.license.get('days_left')} 天，请及时联系客服续费。"))
        elif self.license.get("status") == "expired":  # 授权已经到期时
            self.overlay.open_message(  # 单独说明现有的使用选择
                tr("卡密已过期"),
                tr("可在「模型与密钥」中配置个人 API Key 继续使用，或续费恢复卡密线路。"),
                kind="error")  # 用警示样式显示过期提示

    def _account_busy(self):
        return self.settings_panel is not None and self.settings_panel.busy

    def _open_settings(self, section="account"):
        if self.worker:
            self._toast(tr("请等待当前任务结束或先停止任务"))
            return
        if self.settings_panel:
            self.settings_panel.select(section)
            return
        panel = SettingsPanel(api=self.api, account=self.account, license_info=self.license,
                              section=section, theme=self.theme)
        self.settings_panel = panel
        panel.saved.connect(self._apply_settings)
        panel.cancelled.connect(self._back_to_app)
        panel.license_changed.connect(self._update_license)
        panel.deleted.connect(lambda: self._end_session(tr("账户已注销，已退出登录。")))
        self.pages.addWidget(panel)
        self.pages.setCurrentWidget(panel)
        panel.setFocus()

    def _back_to_app(self):
        if self.settings_panel and not self._account_busy():
            panel, self.settings_panel = self.settings_panel, None
            self.pages.setCurrentWidget(self.splitter)
            self.pages.removeWidget(panel)
            panel.deleteLater()
            self.input.setFocus()

    def _apply_settings(self):  # 让刚保存的偏好立即生效
        old_workdir = self.settings.get("working_dir")  # 先记住旧目录，便于提示是否发生切换
        self.settings = settings.load()  # 重新读取已写入本机的设置
        self._set_language(self.settings.get("language", "zh-CN"))
        self.scale = settings.font_scale(self.settings)  # 更新界面文字倍率
        self.ui_scale = settings.ui_scale(self.settings)  # 单独更新控件尺寸倍率
        self._set_theme(self.settings.get("theme", "dark"))
        # 主题不变时也必须更新字号，不能依赖主题切换分支刷新 QSS。
        self.setStyleSheet(stylesheet(self.theme, self.scale, self.ui_scale))  # 即使主题没变，也要让新的字体倍率生效
        self.chat.set_scale(settings.chat_scale(self.settings))  # 聊天消息采用自己的缩放设置
        self._apply_density()  # 同步调整按钮、输入框和会话行高
        self._populate_models()  # 根据最新密钥刷新模型可用性
        self._back_to_app()
        if self.settings.get("working_dir") != old_workdir:
            self._set_context(self.settings["working_dir"])
        else:
            self._toast(tr("设置已保存"))

    def _logout(self):  # 用户主动要求退出当前账号
        if self.worker:  # 仍有模型或工具任务在运行时
            self._toast(tr("任务运行中，请先停止"))
            return  # 避免任务进行到一半就撤销登录

        def do_logout():  # 用户确认后才实际注销
            self.api.logout()  # 通知服务端结束当前登录
            registry_store.clear_tokens()  # 删除本机保留的登录令牌
            self.hide()  # 先隐藏当前工作台
            self.logout_requested.emit()  # 通知外层切回登录界面

        self.overlay.open_message(  # 退出前显示一次确认提示
            tr("退出登录"), tr("确定退出当前账号？下次使用需要重新登录。"),
            [(tr("取消"), None, False), (tr("退出登录"), do_logout, True)])

    # 窗口关闭时处理后台任务生命周期，避免遗留工作线程。
    def closeEvent(self, event):
        if self._account_busy():
            event.ignore()
            self._toast(tr("正在处理账户请求，请稍后再关闭"))
            return
        if self.worker:  # 如果还有后台会话任务
            self.worker.stop()  # 通知工作线程停止
            if not self.worker.wait(2000):  # 最多等两秒让线程结束
                event.ignore()  # 还没退出就暂时取消关窗
                self._toast(tr("正在停止任务，请等待网络请求结束后再关闭"))
                return  # 暂不销毁仍被使用的窗口
        self.session_timer.stop()  # 关窗前停止定时检查登录状态
        geo = self.saveGeometry().toBase64().data().decode()  # 把窗口位置和大小编码成可保存的文字
        self.settings["window"] = geo  # 存好窗口布局供下次还原
        self.settings["theme"] = self.theme  # 记下关闭时使用的主题
        settings.save(self.settings)  # 把窗口和主题偏好写回本机
        super().closeEvent(event)  # 让 Qt 完成正常的关闭流程
