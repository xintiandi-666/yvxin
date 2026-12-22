"""Yvxin Agent 安装程序（Windows 桌面安装器）。"""  # 负责首次安装、重装和客户端发起的升级

# 安装流程分为路径选择、复制和完成三步；完成后只执行用户明确选择的打开操作。

import shutil  # 用来查目标磁盘还剩多少空间
import sys  # 读取启动参数并返回退出码
import time  # 给旧版客户端留出退出时间
from pathlib import Path  # 处理安装位置和资源路径

from PyQt5.QtCore import QObject, QRunnable, QThreadPool, Qt, QThread, QUrl, pyqtSignal  # 使用界面事件、信号和定时器等基础功能
from PyQt5.QtGui import QIcon, QPixmap, QDesktopServices  # 读取应用图标，调用系统打开目录
from PyQt5.QtWidgets import (QApplication, QCheckBox, QFileDialog, QFrame,  # 创建应用、勾选项、选目录对话框和分组框
                             QHBoxLayout, QLabel, QLineEdit, QMessageBox,  # 排列文字、输入框和消息弹窗
                             QProgressBar, QPushButton, QStackedWidget,  # 显示进度、响应点击并切换页面
                             QTextEdit, QVBoxLayout, QWidget, QScrollArea)  # 显示日志、上下排列控件并支持滚动

import common  # 复用安装路径检查、文件替换和快捷方式等操作
from setup_instance import activate_setup, setup_instance  # 多个安装入口共用一把系统锁

if not getattr(sys, "frozen", False):  # 从源码启动时需要手动把客户端加入查找范围
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "client"))  # 从项目里的客户端目录导入模块

from app.version import APP_VERSION  # 读取客户端版本

VERSION_FILE = common.resource("payload") / "version.txt"  # 找到随包带来的版本文件
VERSION = VERSION_FILE.read_text(encoding="utf-8").strip() if VERSION_FILE.exists() else APP_VERSION  # 从随包带来的版本文件里读取本次安装版本


def latest_version(current):  # 向服务端查询当前可用版本
    # 与客户端使用同一公开地址、手动地址设置及签名校验，无需读取登录令牌。
    from app import settings  # 使用客户端的设置读写逻辑
    from app.api import ServerAPI  # 用客户端发起服务端请求
    data = ServerAPI(settings.load()["server_url"]).get_version(current)  # 通过客户端共用的接口查询可用版本
    if not common.version_tuple(data["version"]):  # 不把格式错误的版本号当作查询成功
        raise ValueError("无效的发行版本")  # 停止这次操作并说明“无效的发行版本”
    return data["version"]  # 只把通过检查的版本号传回安装窗口


class VersionSignals(QObject):  # 把版本检查结果从后台送回安装窗口
    result = pyqtSignal(str)  # 声明结果，方便窗口之间传递事件


class VersionCheck(QRunnable):  # 把联网检查放到工作线程里
    def __init__(self, current):  # 保存本机版本和回传结果用的信号
        super().__init__()  # 先让父类完成基础初始化
        self.current = current  # 保存检查前的本机版本号
        self.signals = VersionSignals()  # 给后台查询准备好回传结果的信号

    def run(self):  # 查询版本并把成功或失败的结果通知界面
        try:  # 在后台查询当前版本是否需要更新
            latest = latest_version(self.current)  # 联网查询本机能升级到的版本
        except Exception:  # 遇到 Exception 时在这里处理
            # 断网、设置损坏或签名校验失败都不能认定为最新版。
            latest = ""  # 先留出位置存放最新版本
        self.signals.result.emit(latest)  # 通知监听结果的窗口更新状态

QSS = """
* { font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 13px; color: #202724; }
#Root, QScrollArea, QScrollArea > QWidget > QWidget { background: #fafaf8; }
QScrollArea { border: 0; }
#Header { background: #fafaf8; border-bottom: 1px solid #d9ded9; }
#Title { font-size: 21px; font-weight: 600; }
#Sub, #Muted { color: #5e6862; font-size: 12px; }
#VersionTag { color: #5e6862; font-size: 12px; padding: 4px 0; }
#Card { background: #ffffff; border: 1px solid #d9ded9; border-radius: 6px; }
#StepOn { color: #2d5746; font-weight: 600; }
#StepOff { color: #69736d; }
#Notice { color: #5e6862; font-size: 12px; padding: 6px 0; }
#SuccessTitle { font-size: 28px; font-weight: 500; }
#Eyeline { color: #2d5746; font-size: 12px; font-weight: 600; }
#Check { color: #2d5746; font-size: 32px; }
#InstallPath { color: #202724; font-size: 14px; }
QLineEdit { background: #ffffff; border: 1px solid #c3cbc4; border-radius: 4px; padding: 9px 12px; selection-background-color: #2d5746; }
QLineEdit:focus { border: 2px solid #2d5746; padding: 8px 11px; }
QPushButton { background: #ffffff; border: 1px solid #c3cbc4; border-radius: 4px; padding: 10px 18px; min-height: 22px; }
QPushButton:hover { border-color: #2d5746; background: #eef2ec; }
QPushButton:focus { border: 2px solid #2d5746; padding: 9px 17px; }
QPushButton:pressed { background: #e0e7df; }
QPushButton#Primary { background: #2d5746; color: #ffffff; border: 1px solid #2d5746; font-weight: 600; }
QPushButton#Primary:hover { background: #203f33; }
QPushButton#Primary:focus { border: 2px solid #99b3a2; }
QPushButton:disabled { color: #69736d; background: #e9ede7; border-color: #d9ded9; }
QProgressBar { border: 0; border-radius: 3px; background: #e2e7df; }
QProgressBar::chunk { background: #2d5746; border-radius: 3px; }
QTextEdit { background: #f1f3ee; border: 1px solid #d9ded9; border-radius: 4px; padding: 8px; font-family: Consolas, monospace; font-size: 12px; color: #5e6862; }
QCheckBox { spacing: 10px; min-height: 30px; }
QCheckBox:focus { outline: 2px solid #2d5746; }
"""  # 上面这组样式会应用到两个窗口



class InstallerWindow(QWidget):  # 手动安装时看到的主窗口
    def __init__(self):  # 设置窗口属性和初始状态
        super().__init__()  # 先让 Qt 建好窗口
        self.setWindowTitle(f"{common.APP_NAME} 安装程序")  # 在标题栏显示应用名和安装用途
        self.setWindowIcon(QIcon(str(common.resource("app_icon.ico"))))  # 使用安装包自带的图标
        self._installing = False  # 还没开始复制文件，此时允许关闭
        self.setMinimumSize(600, 440)  # 窗口不能缩得比这个尺寸更小
        available = QApplication.primaryScreen().availableGeometry()  # 读取主屏幕可用的显示范围
        self.resize(min(780, int(available.width() * .92)),  # 初始宽度取 780 像素和屏宽的 92% 中较小的值
                    min(660, int(available.height() * .90)))  # 高度同样限制在 660 像素和可用高度的 90% 以内
        self.setObjectName("Root")  # 对应样式表里的窗口底色
        self.setStyleSheet(QSS)  # 让窗口和子控件套用安装样式
        self._build_ui()  # 创建页面和按钮

    # ------------------------------------------------------------------
    def _build_ui(self):  # 把顶栏和下面的几个页面组合起来
        root = QVBoxLayout(self)  # 整个窗口从上往下排
        root.setContentsMargins(0, 0, 0, 0)  # 让内容贴着窗口边缘
        root.setSpacing(0)  # 顶栏和内容区之间不额外留空

        root.addWidget(self._header())  # 先放不会随页面滚动的顶栏

        self.stack = QStackedWidget()  # 几个页面共用同一个显示位置
        # 各页独立滚动，避免路径选项页的最小高度把更新按钮推到屏幕外。
        for page in (self._install_page(), self._success_page(), self._installed_page()):  # 把安装、进度和已有安装的页面交给同一个容器
            scroll = QScrollArea()  # 让滚动区域可以滚动查看
            scroll.setWidgetResizable(True)  # 给滚动区域让内容跟随窗口宽度
            scroll.setWidget(page)  # 给滚动区域放入可滚动的内容
            self.stack.addWidget(scroll)  # 把滚动区域放进页面容器
        root.addWidget(self.stack, 1)  # 把页面容器放进项目根目录
        self._check_installed()  # 根据本机版本决定一开始显示哪页

    def _header(self):  # 组合顶部图标、标题和版本号
        header = QWidget()  # 给顶栏一个单独的容器
        header.setObjectName("Header")  # 套用顶栏的背景和分隔线
        header.setFixedHeight(88)  # 顶栏固定为 88 像素高
        layout = QHBoxLayout(header)  # 从左到右排列图文
        layout.setContentsMargins(28, 18, 28, 18)  # 左右留 28 像素，上下留 18 像素
        layout.setSpacing(16)  # 图标和文字之间留 16 像素

        icon = QLabel()  # 留一个位置放图标
        pix = QPixmap(str(common.resource("app_icon.ico")))  # 从安装包读取应用图标
        if not pix.isNull():  # 图标读取成功才缩放
            icon.setPixmap(pix.scaled(36, 36, Qt.KeepAspectRatio, Qt.SmoothTransformation))  # 保持比例，平滑缩放到 36 像素以内
        layout.addWidget(icon)  # 把图标放在顶栏左边

        text = QVBoxLayout()  # 产品名和说明分成上下两行
        text.setSpacing(3)  # 两行文字间隔 3 像素
        title = QLabel("Yvxin Agent")  # 显示产品名
        title.setObjectName("Title")  # 用主标题的字号和字重
        sub = QLabel("Windows 客户端安装")  # 说明正在安装 Windows 客户端
        sub.setObjectName("Sub")  # 副标题用较小的灰字
        text.addWidget(title)  # 先排产品名
        text.addWidget(sub)  # 说明紧跟在产品名下面
        layout.addLayout(text)  # 文字放在图标右边
        layout.addStretch(1)  # 把版本号推到最右边

        tag = QLabel(f"v{VERSION}")  # 版本号前加一个 v
        tag.setObjectName("VersionTag")  # 用较小的字号显示版本
        layout.addWidget(tag, 0, Qt.AlignVCenter)  # 让版本号在顶栏上下居中
        return header  # 把顶栏交给窗口主布局

    def _install_page(self):  # 准备安装路径、选项和进度所在的页面
        page = QWidget()  # 给安装页单独建一个容器
        layout = QVBoxLayout(page)  # 内容按操作顺序向下排
        layout.setContentsMargins(32, 24, 32, 24)  # 左右留 32 像素，上下留 24 像素
        layout.setSpacing(12)  # 各区域间隔 12 像素

        # 步骤条
        steps = QHBoxLayout()  # 把安装步骤排成一行
        steps.setSpacing(18)  # 步骤之间留 18 像素
        self.step_labels = []  # 记下每个步骤的标签，进度变化时要用
        for index, text in enumerate(("01  安装位置", "02  安装", "03  完成")):  # 按顺序创建三个步骤
            label = QLabel(text)  # 把编号和步骤名显示出来
            label.setObjectName("StepOn" if index == 0 else "StepOff")  # 开始时只突出第一步
            self.step_labels.append(label)  # 保留这个标签，后面可以切换颜色
            steps.addWidget(label)  # 把步骤放上进度栏
            if index < 2:  # 只有前两步后面需要分隔线
                line = QLabel("—")  # 用短横线连接两个步骤
                line.setObjectName("StepOff")  # 连接线和未完成步骤一样用灰色
                steps.addWidget(line)  # 把横线放在步骤后面
        steps.addStretch(1)  # 剩余空间放右边，让步骤靠左
        layout.addLayout(steps)  # 步骤栏放在安装页最上面

        # 安装位置卡片
        card = QFrame()  # 用单独的框放路径设置
        card.setObjectName("Card")  # 套用白底圆角样式
        card_layout = QVBoxLayout(card)  # 路径设置分行排列
        card_layout.setContentsMargins(18, 14, 18, 16)  # 给卡片四周留出空白
        card_layout.setSpacing(8)  # 每行之间留 8 像素

        row = QHBoxLayout()  # 标题和磁盘余量放在同一行
        row.addWidget(QLabel("安装位置"))  # 左边写明这是安装位置
        row.addStretch(1)  # 把可用空间提示推到右边
        self.disk_label = QLabel("")  # 先留空，选定磁盘后再更新
        self.disk_label.setObjectName("Muted")  # 用小号灰字显示余量
        row.addWidget(self.disk_label)  # 把磁盘信息放到标题右边
        card_layout.addLayout(row)  # 放入安装位置卡片的第一行

        path_row = QHBoxLayout()  # 路径框和按钮并排显示
        self.path_input = QLineEdit(str(common.default_install_dir()))  # 先填入默认的程序目录
        self.path_input.textChanged.connect(self._update_disk)  # 输入路径发生变化时重算磁盘余量
        self.path_input.setAccessibleName("安装位置")  # 让读屏软件能读出输入框的用途
        self.browse_btn = QPushButton("更改…")  # 提供文件夹选择入口
        self.browse_btn.clicked.connect(self._browse)  # 点击后打开目录选择框
        path_row.addWidget(self.path_input, 1)  # 可用宽度优先留给路径
        path_row.addWidget(self.browse_btn)  # 把更改按钮放到路径框右边
        card_layout.addLayout(path_row)  # 这一行放到磁盘提示下面

        feature = QLabel(  # 准备路径下方的说明
            "程序文件安装在此目录；对话和设置保存在当前用户的数据目录。"  # 告诉用户程序和数据分别存在哪里
        )  # 两类文件的位置用同一条说明展示
        feature.setObjectName("Muted")  # 用灰字区分操作提示
        feature.setWordWrap(True)  # 窗口较窄时自动折行
        card_layout.addWidget(feature)  # 把说明放到路径框下方
        layout.addWidget(card)  # 将整个位置选择区放到安装页

        # 选项
        options = QFrame()  # 单独放置可选操作
        options.setObjectName("Card")  # 沿用路径设置卡片的样式
        opt_layout = QVBoxLayout(options)  # 把选项从上往下排
        opt_layout.setContentsMargins(18, 12, 18, 12)  # 左右留 18 像素，上下留 12 像素
        opt_layout.setSpacing(8)  # 选项间留 8 像素
        opt_title = QLabel("安装选项")  # 为这组选项加标题
        opt_title.setStyleSheet("font-weight:600;")  # 把标题加粗
        opt_layout.addWidget(opt_title)  # 标题放在选项上方
        self.desktop_box = QCheckBox("创建桌面快捷方式")  # 控制是否创建桌面入口
        self.start_box = QCheckBox("创建开始菜单快捷方式")  # 控制是否创建开始菜单入口
        self.desktop_box.setChecked(True)  # 默认勾选桌面快捷方式
        self.start_box.setChecked(True)  # 默认也勾选开始菜单快捷方式
        for box in (self.desktop_box, self.start_box):  # 按桌面、开始菜单的顺序添加
            opt_layout.addWidget(box)  # 把当前复选框放进选项区
        layout.addWidget(options)  # 选项区跟在安装位置下面

        notice = QLabel(  # 准备安装前的两条提醒
            "安装到 Program Files 需要管理员权限。\n"  # 第一行说明安装权限
            "安装完成后，由你选择是否打开应用。"  # 第二行说明何时打开应用由用户选择
        )  # 把两行提示放进同一块文字里
        notice.setObjectName("Notice")  # 套用安装提示样式
        notice.setWordWrap(True)  # 文字太长就换行
        layout.addWidget(notice)  # 把提醒放在进度前面

        # 进度
        self.status = QLabel("准备就绪")  # 先显示可以开始安装
        self.status.setObjectName("Muted")  # 状态说明用小号灰字
        layout.addWidget(self.status)  # 状态栏放在进度条上面
        self.progress = QProgressBar()  # 创建安装进度条
        self.progress.setRange(0, 100)  # 用百分比表示进度
        self.progress.setValue(0)  # 初始进度为零
        self.progress.setFixedHeight(6)  # 只显示一条 6 像素高的细条
        self.progress.setTextVisible(False)  # 不在条上重复显示数字
        layout.addWidget(self.progress)  # 将进度条加入页面

        self.log = QTextEdit()  # 准备记录详细过程的文本框
        self.log.setReadOnly(True)  # 用户可以查看日志但不能编辑
        self.log.setFixedHeight(78)  # 限制日志区占用的高度
        self.log.hide()  # 正常安装时先把日志收起来
        layout.addWidget(self.log)  # 预留出错时显示日志的位置

        layout.addStretch(1)  # 把操作按钮推到页面底部

        # 底部按钮
        footer = QHBoxLayout()  # 底部说明和按钮横向排列
        hint = QLabel("© 2026 huangyvxin")  # 显示版权信息
        hint.setObjectName("Muted")  # 版权信息用较淡的颜色
        footer.addWidget(hint)  # 把版权放在左下角
        footer.addStretch(1)  # 把两个按钮推到右边
        self.cancel_btn = QPushButton("取消")  # 提供取消安装的入口
        self.cancel_btn.clicked.connect(self.close)  # 点击取消就关闭窗口
        self.install_btn = QPushButton("开始安装")  # 创建正式执行安装的按钮
        self.install_btn.setObjectName("Primary")  # 用主色突出安装按钮
        self.install_btn.setMinimumWidth(120)  # 给按钮文字至少留 120 像素宽
        self.install_btn.setMinimumHeight(36)  # 保证按钮有足够的点击高度
        self.install_btn.clicked.connect(self._install)  # 点击后检查路径并开始安装
        footer.addWidget(self.cancel_btn)  # 先放取消按钮
        footer.addWidget(self.install_btn)  # 安装按钮放在最右侧
        layout.addLayout(footer)  # 把操作栏加到页面末尾
        return page  # 将安装页交给页面切换控件

    def _success_page(self):  # 创建安装成功后显示的页面
        page = QWidget()  # 为完成页准备单独的容器
        layout = QVBoxLayout(page)  # 把完成提示、路径和按钮上下排列
        layout.setContentsMargins(36, 40, 36, 28)  # 顶部多留一点空间给完成提示
        layout.setSpacing(18)  # 各部分之间留 18 像素
        eyebrow = QLabel("安装完成 / READY")  # 用中英文标出安装已完成
        eyebrow.setObjectName("Eyeline")  # 这行提示用绿色小字
        layout.addWidget(eyebrow)  # 先放置完成标记
        title = QLabel(f"Yvxin Agent v{VERSION} 安装成功")  # 给标题准备一个文字标签
        title.setObjectName("SuccessTitle")  # 使用完成页的大号字
        layout.addWidget(title)  # 把标题放到完成标记下面
        description = QLabel("Yvxin Agent 已安装到你的电脑。选择下一步，然后关闭安装器。")  # 说明接下来可以选择做什么
        description.setWordWrap(True)  # 空间不足时把说明分行显示
        description.setObjectName("Muted")  # 说明文字用灰色
        layout.addWidget(description)  # 把说明放到标题下方
        layout.addSpacing(8)  # 标题区和路径卡片之间再留 8 像素
        location = QFrame()  # 单独用一个框显示安装目录
        location.setObjectName("Card")  # 给目录框加白底和圆角
        box = QVBoxLayout(location)  # 路径名称和实际地址分两行放
        box.setContentsMargins(20, 18, 20, 18)  # 把文字和路径框边缘隔开
        label = QLabel("安装位置")  # 标出下方文字的含义
        label.setObjectName("Muted")  # 用浅色区分标签和路径
        box.addWidget(label)  # 先放安装位置标签
        self.success_path = QLabel("")  # 安装完成后再填实际路径
        self.success_path.setObjectName("InstallPath")  # 路径用较大、较深的字
        self.success_path.setWordWrap(True)  # 很长的目录也可以换行显示
        self.success_path.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)  # 允许用鼠标或键盘选中路径后复制
        box.addWidget(self.success_path)  # 把实际路径放到标签下方
        layout.addWidget(location)  # 把路径卡片放到完成页
        tips = QLabel("首次打开应用后，请完成账号登录，并配置模型 API Key 或兑换卡密。")  # 告诉首次使用者还需登录并配置模型
        tips.setWordWrap(True)  # 提示太长时允许自动折行
        tips.setObjectName("Muted")  # 使用次要说明的颜色
        layout.addWidget(tips)  # 把首次使用提示放到路径下面
        layout.addStretch(1)  # 让操作栏靠近页面底部
        row = QHBoxLayout()  # 把三个操作放在一行
        row.setSpacing(12)  # 按钮之间留 12 像素
        self.open_dir_btn = QPushButton("打开安装目录")  # 提供查看安装文件的入口
        self.open_dir_btn.clicked.connect(self._open_dir)  # 点击后让系统打开文件夹
        self.done_btn = QPushButton("完成")  # 提供只关闭安装器的操作
        self.done_btn.clicked.connect(self.close)  # 完成按钮直接关窗口
        self.launch_btn = QPushButton("打开应用")  # 提供立即启动客户端的操作
        self.launch_btn.setObjectName("Primary")  # 突出启动按钮
        self.launch_btn.clicked.connect(self._launch)  # 只有点击才去启动应用
        row.addWidget(self.open_dir_btn)  # 打开目录放在左侧
        row.addStretch(1)  # 把另外两个按钮推到右边
        row.addWidget(self.done_btn)  # 右侧先放完成按钮
        row.addWidget(self.launch_btn)  # 最右边放打开应用
        layout.addLayout(row)  # 把操作栏加到完成页
        return page  # 返回建好的完成页

    def _installed_page(self):  # 发现本机版本不低于安装包时显示这一页
        page = QWidget()  # 给已安装提示单独建一页
        layout = QVBoxLayout(page)  # 提示和操作从上往下排
        layout.setContentsMargins(60, 30, 60, 30)  # 两边多留些空白
        layout.setSpacing(14)  # 相邻内容间隔 14 像素
        layout.addStretch(1)  # 上方留出可伸缩的空白
        self.installed_title = QLabel("已安装 Yvxin Agent")  # 给安装状态标题准备一个文字标签
        self.installed_title.setObjectName("SuccessTitle")  # 给安装状态标题指定样式表使用的控件名
        self.installed_title.setAlignment(Qt.AlignCenter)  # 给安装状态标题调整对齐方式
        layout.addWidget(self.installed_title)  # 把安装状态标题放进布局
        self.installed_text = QLabel("")  # 给版本提示准备一个文字标签
        self.installed_text.setTextFormat(Qt.PlainText)  # 给版本提示指定文字的解析方式
        self.installed_text.setObjectName("Muted")  # 用灰字说明已安装的信息
        self.installed_text.setAlignment(Qt.AlignCenter)  # 版本和路径居中显示
        self.installed_text.setWordWrap(True)  # 路径过长就换行
        layout.addWidget(self.installed_text)  # 在标题下显示安装详情
        layout.addStretch(1)  # 把底部按钮和提示隔开
        row = QHBoxLayout()  # 操作按钮并排放
        row.addStretch(1)  # 让按钮组靠右
        self.reinstall_btn = QPushButton("重新安装")  # 创建“重新安装”按钮
        self.reinstall_btn.clicked.connect(self._force_reinstall)  # 点击重新安装按钮时调用 _force_reinstall
        self.retry_btn = QPushButton("重新检查")  # 创建“重新检查”按钮
        self.retry_btn.clicked.connect(self._check_installed)  # 点击重试按钮时调用 _check_installed
        close = QPushButton("关闭")  # 提供直接退出的按钮
        close.clicked.connect(self.close)  # 关闭安装窗口
        self.installed_action = QPushButton("打开应用")  # 创建“打开应用”按钮
        self.installed_action.setObjectName("Primary")  # 给安装操作按钮指定样式表使用的控件名
        self.installed_action.setMinimumWidth(132)  # 给安装操作按钮限制最小宽度 132
        self.installed_action.clicked.connect(self._installed_action)  # 点击安装操作按钮时调用 _installed_action
        row.addWidget(self.retry_btn)  # 把重试按钮放进当前行
        row.addWidget(self.reinstall_btn)  # 把重新安装按钮放进当前行
        row.addWidget(close)  # 把关闭按钮放进当前行
        row.addWidget(self.installed_action)  # 把安装操作按钮放进当前行
        layout.addLayout(row)  # 把按钮组加到页面底部
        return page  # 返回已安装提示页

    def _check_installed(self):  # 比较本机版本和安装包版本
        info = common.installed_info()  # 查找现有客户端
        if not info:  # 电脑上没有找到客户端时
            self.stack.setCurrentIndex(0)  # 没有现成安装时先显示普通安装页
            return  # 这里不需要继续检查旧版本
        self.installed_info = info  # 保留找到的安装信息，供稍后升级使用
        self.path_input.setText(str(info["location"]))  # 回填实际安装目录，避免另装一份
        self.stack.setCurrentIndex(2)  # 切到已有程序的版本检查页
        self.retry_btn.hide()  # 检查过程中先收起重试按钮
        self.reinstall_btn.hide()  # 版本未确定时先不提供重装
        self.installed_action.setEnabled(False)  # 等结果回来再允许执行安装操作
        self.installed_title.setText("已安装 Yvxin Agent")  # 标题说明本机已经安装过客户端
        self.installed_text.setText(f"{info['location']}\n正在检查最新版本…")  # 展示检测到的本机版本和位置
        self.check = VersionCheck(info["version"] or "0.0.0")  # 把本机版本交给后台查询任务
        self.check.signals.result.connect(self._version_checked)  # 结果回来后让界面决定下一步操作
        QThreadPool.globalInstance().start(self.check)  # 交给线程池联网，保持窗口可以响应

    def _version_checked(self, latest):  # 比较本机版本、安装包版本和线上版本
        info = self.installed_info  # 取出刚才确认过的本机安装信息
        current = common.version_tuple(info["version"])  # 把已安装版本拆成可以比较的数字
        bundled = common.version_tuple(VERSION)  # 读取手头安装包的版本
        online = common.version_tuple(latest)  # 线上查询失败时不假定本机已是最新
        version = f"v{info['version']}" if current else "未知版本"  # 准备显示本机版本，没有记录时另外提示
        self.retry_btn.setVisible(not online)  # 连不上服务时给用户重试入口
        self.reinstall_btn.setVisible(current == bundled and online <= bundled and info["complete"])  # 结合版本判断能不能使用当前安装包重装
        self.installed_action.setEnabled(True)  # 检查结束后恢复主操作按钮
        self.action = "open"  # 默认操作是打开现有程序
        if not info["complete"]:  # 缺版本文件或卸载器时优先考虑修复
            title = "安装文件不完整"  # 提示是哪类安装问题
            if current > bundled or online > bundled:  # 本机或线上有更高版本时不能用旧包覆盖
                message = "请使用官网最新安装包在原目录修复。"  # 建议下载匹配的新安装包再修复
                self.action = "download"  # 把主按钮改成前往下载页
            else:  # 当前包足以完成修复
                message = "可以在原目录修复安装，对话和设置会保留。"  # 说明修复保留本机设置和对话
                self.action = "repair"  # 主按钮改为修复现有安装
        elif online > max(current, bundled):  # 线上版本比本机和手头安装包都新
            title = f"发现新版本 v{latest}"  # 直接显示可用的新版本号
            message = "此安装包版本较旧，请在客户端点击「立即更新」。"  # 解释为什么要通过客户端继续更新
            self.action = "client"  # 让已安装客户端接手最新版下载
        elif current < bundled:  # 当前安装包比电脑上的版本新
            title = f"可更新到 v{VERSION}"  # 告诉用户这次能升到哪个版本
            message = "将使用此安装包在原目录更新，保留对话和设置，完成后自动打开应用。"  # 说明会沿用原来的安装位置
            self.action = "update"  # 使用手里的安装包直接升级
        elif not online:  # 未拿到线上版本时只能比较本地两份版本
            title = "已安装 Yvxin Agent"  # 只说明本机已安装程序
            message = "本机版本不低于此安装包，无需重复安装。"  # 说明手头的安装包不能提供更高版本
        elif current > online:  # 本机比官网发布的版本还新
            title = "已安装更高版本"  # 明确告知用户已装了更高版本
            message = f"当前版本高于官网发布的 v{latest}，无需安装。"  # 显示对比所用的线上版本号
        else:  # 本机与官网版本相同
            title = "已安装 Yvxin Agent"  # 提示已安装，无需再装一份
            message = "当前安装版本为最新版，无需重复安装。"  # 只有确实查到线上版本才说已经是最新
        if not online:  # 没有查询结果时补上网络提示
            message = "无法在线确认最新版本，请检查网络和服务地址。\n" + message  # 说明如何重试或检查服务地址
        self.installed_title.setText(title)  # 更新安装页标题
        self.installed_text.setText(f"已安装 {version}  ·  {info['location']}\n\n{message}")  # 把版本对比结果放到说明区域
        self.installed_action.setText({  # 根据选定操作决定主按钮上的文字
            "update": "立即更新", "client": "打开客户端更新", "open": "打开应用",  # 本地升级和打开客户端更新用不同文案
            "repair": "修复安装", "download": "前往下载页",  # 区分原地修复和重新下载安装包
        }[self.action])  # 取出本次操作对应的按钮名

    def _installed_action(self):  # 根据检查结果执行更新、修复或打开客户端
        if self.action == "repair":  # 本机文件缺失且当前包可以修复
            self._force_reinstall()  # 直接在原来的位置修复
        elif self.action == "download":  # 需要新安装包时打开官网下载页
            from app import settings  # 读取已经配置好的服务地址
            QDesktopServices.openUrl(QUrl(settings.DEFAULTS["server_url"] + "/download"))  # 交给系统默认浏览器打开
        elif self.action in ("update", "client"):  # 本地升级和客户端更新都要先核对运行状态
            if common.client_running():  # 避免正在使用的客户端文件被覆盖
                QMessageBox.information(self, "程序正在运行", "请先保存工作并退出 Yvxin Agent，再点击更新。")  # 提醒用户先保存工作再退出
                return  # 保留当前安装窗口，等用户准备好
            if self.action == "client":  # 线上版本更新时让客户端接手
                self._launch_installed()  # 打开已经装好的客户端
                return  # 不再运行本地覆盖安装
            self.installed_action.setEnabled(False)  # 升级开始前防止连续点击
            self.upgrade = UpgradeWindow(self.installed_info["location"], VERSION)  # 把原来的安装位置传给升级窗口
            self.upgrade.show()  # 显示更新进度
            self.close()  # 关掉不再使用的选择页
        else:  # 其他情况直接启动已有程序
            self._launch_installed()  # 打开原目录里的主程序

    def _force_reinstall(self):  # 从已安装提示页进入重装流程
        self.path_input.setText(str(self.installed_info["location"]))  # 重新安装时自动填入原来的路径
        self.stack.setCurrentIndex(0)  # 回到第一张安装设置页
        self.status.setText("将重新安装当前版本（保留对话记录）")  # 告诉用户重装时保留对话

    def _launch_installed(self):  # 直接打开先前装好的客户端
        info = getattr(self, "installed_info", None)  # 取出检查版本时记下的安装信息
        if info:  # 找到已有安装时沿用原目录
            try:  # 让启动错误留在当前窗口显示
                common.launch_client(Path(info["exe"]))  # 使用找到的主程序路径启动
            except OSError as exc:  # 捕获系统报告的启动问题
                QMessageBox.warning(self, "无法启动客户端", str(exc))  # 把启动失败的原因显示出来
                return  # 保留窗口，方便再次操作
        self.close()  # 没有启动报错就关闭安装器

    # ------------------------------------------------------------------
    def _browse(self):  # 让用户重新选择安装位置
        path = QFileDialog.getExistingDirectory(self, "选择安装目录", self.path_input.text())  # 从输入框中的路径开始浏览
        if path:  # 确认选择了文件夹才改动地址
            self.path_input.setText(str(Path(path) / "YvxinAgent"))  # 在所选目录下面加上专用的程序文件夹

    def _update_disk(self):  # 更新所选磁盘的剩余空间提示
        try:  # 尝试查询当前路径对应的磁盘
            target = Path(self.path_input.text().strip())  # 取出用户输入的路径，去掉首尾空白
            anchor = target.anchor or Path.home().anchor  # 路径里没有盘符时用用户目录所在的盘
            _, _, free = shutil.disk_usage(anchor)  # 只取可用字节数
            self.disk_label.setText(f"该磁盘可用 {free / 1024 / 1024 / 1024:.1f} GB")  # 换算成 GB，保留一位小数
        except OSError:  # 路径或磁盘暂时读不到时
            self.disk_label.setText("")  # 清空旧数值，避免显示另一个盘的余量

    def _write(self, text: str):  # 同步更新日志和当前状态
        self.log.append(text)  # 保留每一步的详细记录
        self.status.setText(text)  # 上方只显示最新的消息
        QApplication.processEvents()  # 让界面有机会立即刷新

    # 复制期间禁用会改变安装目标的控件；成功只切换完成页，不自动启动应用。
    def _install(self):  # 准备把程序装到选定的位置
        if self._installing or self.stack.currentIndex() != 0:  # 正在安装或当前页面不适合安装时忽略重复操作
            return  # 已在安装或不在路径页时忽略重复操作
        target = Path(self.path_input.text().strip())  # 读取并整理目标路径
        if not target.is_absolute():  # 相对路径可能因启动位置而改变
            QMessageBox.warning(self, "路径无效", "请选择绝对路径")  # 提示改用完整路径
            return  # 让用户先修正路径
        try:  # 检查路径并尝试准备安装目录
            target = common.validate_install_dir(target)  # 排除系统目录和磁盘根目录等位置
            target.mkdir(parents=True, exist_ok=True)  # 目录不存在就连同上级一起创建
        except (OSError, ValueError) as exc:  # 处理无效路径和创建目录失败的情况
            QMessageBox.critical(self, "无法创建目录", str(exc))  # 显示具体的目录错误
            return  # 准备失败时不进入安装

        existing = (target / common.EXE_NAME).exists()  # 看目标位置有没有同名主程序
        if existing:  # 准备替换现有客户端时
            if QMessageBox.question(  # 先让用户确认覆盖操作
                self, "已安装",  # 标明已经检测到安装记录
                "目标目录已有程序文件。\n\n覆盖安装会保留对话和设置。是否继续？"  # 覆盖已有程序前先解释哪些内容会保留
            ) != QMessageBox.Yes:  # 没有明确同意覆盖时
                return  # 停留在原页面

        if common.client_running():  # 看旧客户端是否还在运行
            if QMessageBox.question(  # 结束进程前先询问用户
                self, "程序正在运行",  # 把正在运行的情况写进弹窗标题
                "检测到 Yvxin Agent 正在运行。\n\n是否自动结束进程并继续安装？"  # 询问是否同意关闭程序继续安装
            ) != QMessageBox.Yes:  # 未选择同意时
                return  # 停止本次安装
            if not common.stop_client():  # 同意后尝试关闭进程并检查结果
                QMessageBox.critical(self, "无法结束进程",  # 结束进程失败时显示错误
                                     "请手动退出 Yvxin Agent 后重试。")  # 提示手动退出后再安装
                return  # 客户端还在运行就不要覆盖文件
            self._write("已结束正在运行的旧程序")  # 记下旧程序已经退出

        payload = common.resource("payload")  # 找到安装包内的程序文件
        if not all((payload / name).is_file() for name in (common.EXE_NAME, "Uninstall.exe", "version.txt")):  # 检查主程序、卸载器和版本文件是否齐全
            QMessageBox.critical(self, "安装包损坏", "未找到内置程序文件")  # 缺少文件就提示安装包不完整
            return  # 不继续安装残缺的程序

        self._installing = True  # 标记正在安装，防止窗口中途关闭
        self._set_step(1)  # 突出显示第二步
        self.browse_btn.setEnabled(False)  # 暂时禁止重新选目录
        self.desktop_box.setEnabled(False)  # 锁定桌面快捷方式选项
        self.start_box.setEnabled(False)  # 锁定开始菜单选项
        self.install_btn.setEnabled(False)  # 避免重复点击开始安装
        self.cancel_btn.setEnabled(False)  # 复制期间不允许取消
        self.path_input.setEnabled(False)  # 禁止直接修改路径文字
        self._write(f"安装目录：{target}")  # 记录实际使用的安装目录
        self.progress.setValue(4)  # 显示准备工作已完成

        try:  # 安装期间出错后要恢复界面
            common.install_payload(payload, target)  # 把程序文件安装到核对过的目录
            self.progress.setValue(74)  # 复制结束，进度更新到 74%
            self._write("程序文件复制完成")  # 在日志里记下复制结果

            self.progress.setValue(82)  # 进入系统登记阶段

            common.write_uninstall_entry(target, VERSION)  # 将安装目录和版本写入卸载信息
            self._write("已注册到「设置 → 应用」列表")  # 记录程序已加入系统应用列表
            QApplication.processEvents()  # 刷新登记结果

            exe = target / common.EXE_NAME  # 找出快捷方式要指向的主程序
            if self.desktop_box.isChecked():  # 用户勾选了桌面快捷方式时
                self._write("正在创建桌面快捷方式…")  # 提示即将创建桌面入口
                QApplication.processEvents()  # 先让界面显示这条提示
                common.make_shortcut(common.desktop_dir() / f"{common.APP_NAME}.lnk", exe)  # 在当前用户桌面创建指向主程序的链接
            if self.start_box.isChecked():  # 用户勾选了开始菜单快捷方式时
                self._write("正在创建开始菜单快捷方式…")  # 提示即将添加菜单入口
                QApplication.processEvents()  # 刷新当前进度提示
                common.make_shortcut(common.start_menu_dir() / f"{common.APP_NAME}.lnk", exe)  # 将客户端链接加入开始菜单
            self._write("快捷方式创建完成")  # 记录快捷方式处理结束
            self.progress.setValue(100)  # 进度条走到终点
            self._target = target  # 记住安装路径供完成页使用
            self.success_path.setText(str(target))  # 把安装路径显示在完成页上
            self._installing = False  # 解除关闭限制
            self._set_step(2)  # 把进度步骤切到完成
            self.stack.setCurrentIndex(1)  # 切换到安装成功页
        except Exception as exc:  # noqa: BLE001  # 安装过程出错后恢复可操作状态
            self._installing = False  # 重新允许关闭窗口
            self._set_step(0)  # 回到选择安装位置的步骤
            self.browse_btn.setEnabled(True)  # 恢复选择文件夹的按钮
            self.desktop_box.setEnabled(True)  # 允许调整桌面快捷方式
            self.start_box.setEnabled(True)  # 允许调整开始菜单快捷方式
            self.log.show()  # 展开日志，方便查看出错前的操作
            self.progress.setValue(0)  # 把进度条归零
            self.install_btn.setEnabled(True)  # 允许再次安装
            self.cancel_btn.setEnabled(True)  # 允许取消并退出
            self.path_input.setEnabled(True)  # 重新允许编辑路径
            self._write(f"安装失败：{exc}")  # 把异常原因写进日志
            QMessageBox.critical(self, "安装失败", str(exc))  # 弹窗提醒这次安装失败

    def _set_step(self, current):  # 按当前步骤刷新进度栏的颜色
        for index, label in enumerate(self.step_labels):  # 逐一查看三个步骤的标签
            label.setObjectName("StepOn" if index == current else "StepOff")  # 当前步骤用深绿色，其余用灰色
            label.style().unpolish(label)  # 先移除标签原来的样式
            label.style().polish(label)  # 按新的名称重新应用样式

    # 复制阶段不允许关闭，避免用户中断导致半安装状态。
    def closeEvent(self, event):  # 处理窗口关闭请求
        if self._installing:  # 还在安装时
            event.ignore()  # 忽略本次关闭请求
            return  # 留在安装窗口
        super().closeEvent(event)  # 其他情况下按 Qt 默认方式关闭

    # 打开文件夹成功才退出；失败保留窗口以便重试。
    def _open_dir(self):  # 用系统文件管理器查看安装目录
        target = getattr(self, "_target", None)  # 取安装成功时保存的路径
        if target is None or not target.is_dir():  # 检查这个目录是否仍然存在
            QMessageBox.warning(self, "无法打开目录", "安装目录不存在，请检查是否已被移动或删除。")  # 提示用户检查路径有没有变化
            return  # 保留当前窗口
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(target))):  # 把本地路径交给 Windows 打开
            QMessageBox.warning(self, "无法打开目录", "Windows 未能打开安装目录，请重试。")  # 系统没有成功打开时提醒重试
            return  # 先别退出安装器
        self.close()  # 成功打开目录后关闭窗口

    # 启动应用成功后退出安装器；启动异常显示在当前窗口。
    def _launch(self):  # 从完成页启动新装好的应用
        if getattr(self, "_target", None):  # 确认已经记下安装目录
            try:  # 尝试运行主程序
                common.launch_client(self._target / common.EXE_NAME)  # 用这次安装的目录找到客户端
            except OSError as exc:  # 处理文件不存在或权限不足等错误
                QMessageBox.warning(self, "无法启动客户端", str(exc))  # 显示系统返回的启动错误
                return  # 保留页面供用户再次尝试
        self.close()  # 没有启动错误就退出安装器


def silent_install(target_text: str) -> int:  # 按命令行给出的路径安装，不显示安装窗口
    target = common.validate_install_dir(Path(target_text))  # 检查命令行传来的安装位置
    payload = common.resource("payload")  # 定位安装包自带的文件
    if not (payload / "YvxinAgent.exe").exists():  # 确认包内带有客户端主程序
        print("安装包损坏：缺少 YvxinAgent.exe")  # 在控制台说明缺少的文件
        return 1  # 用非零退出码表示失败
    if common.client_running():  # 已有客户端在运行时
        if not common.stop_client():  # 先结束进程再替换文件
            return 1  # 没能停下就报告失败
    common.install_payload(payload, target)  # 安装程序文件
    common.write_uninstall_entry(target, VERSION)  # 注册 Windows 卸载信息
    common.make_shortcut(common.desktop_dir() / f"{common.APP_NAME}.lnk",  # 在桌面创建快捷方式
                         target / common.EXE_NAME)  # 链接指向这次安装的客户端
    common.make_shortcut(common.start_menu_dir() / f"{common.APP_NAME}.lnk",  # 在开始菜单创建快捷方式
                         target / common.EXE_NAME)  # 菜单入口也指向同一个程序
    print(f"INSTALLED {target}")  # 打印成功安装的位置
    return 0  # 用零退出码表示成功


class UpgradeWorker(QThread):  # 让自动升级在后台线程完成
    progress = pyqtSignal(int, str)  # 把进度值和提示文字一起送到界面

    def __init__(self, target, version):  # 接收更新目标和预期版本
        super().__init__()  # 初始化 Qt 线程
        self.target = target  # 记下要更新的安装目录
        self.version = version  # 记下调用方要求安装的版本
        self.error = ""  # 出错时把原因留在这里

    def run(self):  # 线程启动后执行实际升级
        try:  # 收集错误并交给更新窗口显示
            target = common.validate_install_dir(self.target)  # 核查安装目录的实际位置
            if self.version != VERSION or not self.target.is_absolute():  # 安装包版本必须匹配，并且路径要完整
                raise ValueError("安装包版本或安装路径不匹配，请重新检查更新。")  # 版本或路径不对就停止升级
            installed = common.installed_info()  # 读取本机安装记录
            if not installed or installed["location"].resolve() != target:  # 检查请求的目录是否就是当前安装位置
                raise ValueError("更新路径与已安装应用不一致，请使用官网安装包修复。")  # 找不到匹配的安装记录时提示用安装包修复
            if not all((target / name).is_file() for name in common.PROGRAM_FILES):  # 确认现有安装文件一个都不少
                raise ValueError("原安装目录不完整，请使用官网安装包修复。")  # 缺文件就先修复原安装
            old = common.version_tuple((target / "version.txt").read_text(encoding="utf-8-sig").strip())  # 覆盖前最后核对一次磁盘上的程序版本
            if not old:  # 没读到有效版本时不能贸然覆盖
                raise ValueError("原版本信息损坏，请使用官网安装包修复。")  # 提示改用官网安装包修复
            if old > common.version_tuple(VERSION):  # 本机比当前包还新就停止更新
                raise ValueError("本机已安装更高版本。")  # 明确说明不能降级
            if old == common.version_tuple(VERSION):  # 版本完全相同时不用替换文件
                self.progress.emit(100, "已安装当前版本，正在打开应用…")  # 把进度直接显示为完成
                common.launch_client(target / common.EXE_NAME)  # 启动已经安装的客户端
                return  # 跳过后面的更新步骤
            # 只等待原客户端自行退出，不强制结束其他用户的进程。
            self.progress.emit(5, "正在等待旧版退出…")  # 提醒用户正在等待旧版退出
            deadline = time.monotonic() + 90  # 用不受系统时钟调整影响的计时器等 90 秒
            while common.client_running():  # 旧版还没退出时反复检查
                if time.monotonic() >= deadline:  # 检查等待时间是否用完
                    raise RuntimeError("旧版仍在运行，请关闭后重试。")  # 一直没退出就提示关闭后再试
                time.sleep(0.5)  # 隔半秒再检查一次
            common.install_payload(common.resource("payload"), target, self.progress.emit)  # 安装新版文件，同时把实时进度发给界面
            self.progress.emit(95, "正在更新版本信息…")  # 文件换好后提示正在登记版本
            common.write_uninstall_entry(target, VERSION)  # 更新系统应用列表里的版本信息
            self.progress.emit(100, "安装完成，正在打开应用…")  # 通知窗口更新结束，准备启动客户端
            common.launch_client(target / common.EXE_NAME)  # 升级结束后从原目录启动新版本
        except Exception as exc:  # 后台升级任何一步出错时
            self.error = str(exc)  # 把错误文字留给窗口


class UpgradeWindow(QWidget):  # 自动更新时的简化进度窗口
    """客户端更新和手动打开新版安装包共用原目录更新流程。"""  # 让自动更新和手动更新遵循相同的文件替换流程

    def __init__(self, target, version):  # 根据目标路径和版本建立更新窗口
        super().__init__()  # 先初始化基础窗口
        self.setWindowTitle("Yvxin Agent 更新")  # 让标题栏表明这是更新流程
        self.setWindowIcon(QIcon(str(common.resource("app_icon.ico"))))  # 沿用客户端图标
        self.setObjectName("Root")  # 使用与安装窗口相同的底色
        self.setStyleSheet(QSS)  # 应用共用的窗口样式
        self.setMinimumWidth(420)  # 窗口至少 420 像素宽
        layout = QVBoxLayout(self)  # 标题、进度和提示从上往下排
        layout.setContentsMargins(28, 24, 28, 24)  # 四周留出显示文字的空间
        layout.setSpacing(16)  # 每一块之间隔 16 像素
        title = QLabel(f"正在安装 v{VERSION}")  # 显示本次安装的版本
        title.setObjectName("Title")  # 套用主标题的字号
        layout.addWidget(title)  # 把版本标题放在最上面
        self.bar = QProgressBar()  # 创建更新进度条
        self.bar.setTextVisible(False)  # 百分比由下面的提示文字显示
        self.bar.setFixedHeight(8)  # 进度条高 8 像素
        layout.addWidget(self.bar)  # 把进度条放到标题下面
        self.message = QLabel("正在准备更新…")  # 开始时先显示准备提示
        layout.addWidget(self.message)  # 进度条下显示当前操作
        self.worker = UpgradeWorker(target, version)  # 建立负责这次更新的后台任务
        self.worker.progress.connect(self._progress)  # 收到进度后更新进度条和文字
        self.worker.finished.connect(self._finish)  # 线程结束后检查有没有报错
        self.worker.start()  # 正式启动后台升级

    def _progress(self, value, text):  # 把线程发来的进度显示出来
        self.bar.setValue(value)  # 按完成比例填充进度条
        self.message.setText(f"{text}  {value}%")  # 把进度百分比接在当前状态后面

    def _finish(self):  # 处理更新线程结束后的结果
        if self.worker.error:  # 检查后台有没有留下错误
            QMessageBox.warning(self, "更新未完成", self.worker.error)  # 显示更新未完成的原因
        self.close()  # 结束更新窗口

    def closeEvent(self, event):  # 处理用户手动关闭更新窗口的操作
        if self.worker.isRunning():  # 升级线程还在工作时
            event.ignore()  # 拒绝中途关窗
        else:  # 线程已经结束时
            super().closeEvent(event)  # 按正常方式关闭


def main():  # 按启动参数选择安装方式
    with setup_instance() as primary:  # 安装和更新共用同一个 Windows 互斥对象
        if not primary:  # 已有安装器时不要再开一份
            if "--silent" not in sys.argv:  # 静默安装不需要弹出交互窗口
                activate_setup()  # 把之前打开的安装窗口调到前台
            return 1 if "--silent" in sys.argv else 0  # 静默调用方通过退出码得知本次没有执行
        return run_setup()  # 只有第一个安装进程能继续


def run_setup():  # 启动安装界面前先检查有没有其他安装进程
    if "--silent" in sys.argv:  # 检查是否要求静默安装
        index = sys.argv.index("--silent")  # 找到静默开关在参数列表里的位置
        if len(sys.argv) <= index + 1:  # 检查开关后面有没有给出目录
            print("用法: YvxinAgent-Setup.exe --silent <安装目录>")  # 提示命令的正确写法
            return 2  # 用退出码 2 表示参数缺失
        return silent_install(sys.argv[index + 1])  # 把后一个参数当作安装目录

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)  # 让窗口随高分辨率屏幕的缩放设置调整
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)  # 高分屏上使用对应清晰度的图标
    app = QApplication(sys.argv)  # 创建 Qt 应用并传入启动参数
    if len(sys.argv) == 4 and sys.argv[1] == "--update":  # 更新模式需要额外的路径和版本两个参数
        win = UpgradeWindow(Path(sys.argv[2]), sys.argv[3])  # 用指定路径和版本打开更新窗口
    else:  # 普通启动时进入手动安装流程
        win = InstallerWindow()  # 创建完整的安装窗口
        win._update_disk()  # 先显示默认磁盘的可用空间
    win.show()  # 显示选定的窗口
    return app.exec_()  # 启动安装界面的事件循环


if __name__ == "__main__":  # 从这个脚本直接启动时
    sys.exit(main())  # 把运行结果交给操作系统
