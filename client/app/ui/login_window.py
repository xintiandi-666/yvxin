"""桌面登录窗口：发起浏览器授权，并通过后台轮询获取登录结果与账号信息。"""  # 负责版本检查、恢复上次登录和浏览器授权

import re  # 检查服务端返回的版本号格式
import secrets  # 为每次登录生成独立的随机串
from urllib.parse import quote  # 把设备名等内容转成能放进网址的形式

from ..i18n import set_language, tr  # 让登录窗口使用客户端选中的语言
from .language import bind_shell, language_buttons  # 准备语言切换按钮和固定文案的刷新方法
from PyQt5.QtCore import Qt, QThreadPool, QUrl, pyqtSignal  # 使用 Qt 的线程池、网址和窗口信号
from PyQt5.QtGui import QDesktopServices, QIcon, QKeySequence, QPixmap  # 通过桌面服务打开链接，并加载图标和快捷键
from PyQt5.QtWidgets import (QApplication, QFrame, QHBoxLayout, QInputDialog,  # 准备应用窗口、面板布局和输入对话框
                             QLabel, QMessageBox, QProgressBar, QPushButton,  # 引入提示、进度条和操作按钮
                             QShortcut, QVBoxLayout, QWidget)  # 补上快捷键、纵向布局及基础窗口

from .. import registry_store, settings  # 读取本机登录记录和客户端设置
from ..api import ServerAPI  # 通过客户端接口查询账号、版本和票据
from ..paths import ICON_PATH  # 取得程序图标所在位置
from ..updater import UpdateDownload, start_update  # 后台下载安装包，校验后启动更新
from ..version import APP_VERSION  # 显示和比较当前客户端版本
from ..workers import MeWorker, PollWorker, VersionWorker  # 让账号查询、票据轮询和检查更新都在后台进行
from .styles import scale_css  # 让登录页字号跟随用户设置

QSS = """
#LoginRoot { background: #fbfbf9; }
#BrandPanel { background: #f4f4f1; }
#BrandTitle { font-size: 26px; font-weight: 700; letter-spacing: -.6px; }
#BrandVersion { color: #8a8a85; font-size: 12px; }
#BrandDesc { color: #5f5f59; font-size: 13.5px; line-height: 1.7; }
#Feature { color: #6f6f68; font-size: 12.5px; }
#RightPanel { background: #ffffff; }
#Chip { border: 1px solid #818998; border-radius: 13px; padding: 4px 11px; }
#Chip:checked { background: #dce6ff; color: #172741; border-color: #aabbdd; }
#Eyebrow { color: #8a8a85; font-size: 11px; font-weight: 600; letter-spacing: 2px; }
#LoginTitle { font-size: 30px; font-weight: 700; letter-spacing: -.8px; }
#LoginSub { color: #8a8a85; font-size: 13px; line-height: 1.7; }
#PrimaryBtn {
    background: #1d1d1b; color: #ffffff; border: 0; border-radius: 12px;
    font-size: 14.5px; font-weight: 600;
}
#PrimaryBtn:hover { background: #000000; }
#PrimaryBtn:disabled { background: #d8d8d2; color: #8a8a85; }
#Steps { background: #f7f7f4; border-radius: 12px; }
#StepNum { background: #e9e8e3; color: #5f5f59; border-radius: 9px; font-size: 11px; font-weight: 600; }
#StepText { color: #6f6f68; font-size: 12.5px; }
#StepsTitle { color: #8a8a85; font-size: 11.5px; font-weight: 600; }
#LinkBtn { background: transparent; border: 0; color: #8a8a85; font-size: 11.5px; padding: 2px; }
#LinkBtn:hover { color: #1d1d1b; }
#Status { color: #8a8a85; font-size: 12.5px; }
#Contact { color: #a3a39c; font-size: 11px; }
#Update { background: #f3f6f3; border-radius: 14px; padding: 8px; }
#Update QLabel { color: #315b49; font-size: 13px; }
QProgressBar { border: 0; border-radius: 3px; background: #ecece7; height: 5px; }
QProgressBar::chunk { background: #1d1d1b; border-radius: 3px; }
"""  # 登录页会在使用时按当前字号设置缩放


# 深色模式下，登录面板和左侧品牌区分开配色
DARK_QSS = """
#LoginRoot, #RightPanel { background: #151517; }
#LoginRoot QWidget { color: #efeff1; }
#BrandPanel { background: #353b44; }
#BrandVersion, #BrandDesc, #Feature, #Eyebrow, #LoginSub, #StepText,
#StepsTitle, #LinkBtn, #Status, #Contact { color: #b2b7c0; }
#Steps, #Update { background: #2b2b2e; }
#StepNum, QProgressBar { background: #444a53; }
#Update QLabel { color: #c4d9ff; }
#LoginRoot #PrimaryBtn { background: #e6ecf8; color: #151517; }
#LoginRoot #PrimaryBtn:hover { background: #ffffff; }
#LoginRoot #PrimaryBtn:disabled { background: #444a53; color: #b2b7c0; }
QProgressBar::chunk { background: #82afff; }
"""  # 深色模式下单独调整登录卡片和输入控件的颜色


class LoginWindow(QWidget):  # 让登录窗口统一接收各个后台任务的结果
    login_success = pyqtSignal(dict, object)  # payload, api  # 把登录结果和可以继续发请求的客户端一起交给主窗口

    def __init__(self, app_settings: dict):  # 按本地设置准备登录窗口
        super().__init__()  # 先初始化 Qt 窗口
        self.settings = app_settings  # 保留启动时加载的设置
        set_language(self.settings.get("language"))  # 先读上次保存的语言，再创建界面
        self.scale = settings.font_scale(app_settings)  # 读取用户选择的字号倍率
        self.poll_worker = None  # 还没开始等待网页登录
        self.version_data = None  # 暂时没有可用的发行信息
        self.version_verified = False  # 版本检查通过前不允许登录
        self._closed = False  # 用这个标志忽略关窗后才到达的结果
        self.worker_version = None  # 留出后台版本检查任务的位置
        self.worker_me = None  # 等待账号恢复任务启动
        self.download = None  # 更新安装包还没有开始下载
        self._restored = None  # 先不假定上次登录能恢复
        self.server_url = self.settings.get("server_url", settings.DEFAULTS["server_url"]).rstrip("/")  # 读取服务地址并去掉末尾多余的斜杠
        self.setWindowTitle("Yvxin Agent · 登录")  # 设置任务栏和标题栏显示的名称
        self.setWindowIcon(QIcon(str(ICON_PATH)))  # 使用程序自带图标
        self.setObjectName("LoginRoot")  # 对应样式表里的窗口背景
        dark = self.settings.get("theme", "dark") == "dark"  # 检查上次是否使用深色外观
        self.setStyleSheet(scale_css(QSS + (DARK_QSS if dark else ""), self.scale))  # 按当前主题和缩放比例应用登录页样式
        self._apply_size()  # 按可用屏幕大小调整窗口
        self._build_ui()  # 摆放左右两块内容
        self.dynamic = (self.title, self.login_btn, self.update_btn, self.update_label, self.status)  # 记下登录和检查更新时会反复变化的控件
        self.refresh_copy = bind_shell(self, self.dynamic)  # 固定文字只需登记一次，动态提示另外处理
        for widget in self.dynamic:  # 逐个保存当前状态对应的提示语
            self._copy(widget, widget.text())  # 保留中文原文，切换语言时可以重新翻译
        self.setWindowTitle(tr("Yvxin Agent · 登录"))  # 窗口标题也跟着界面语言变化
        # 服务器地址默认隐藏，仅内网调试时用快捷键打开
        self._server_shortcut = QShortcut(QKeySequence("Ctrl+Shift+S"), self)  # 为修改服务地址保留快捷键
        self._server_shortcut.activated.connect(self._server_settings)  # 触发快捷键时打开地址设置
        self._startup_check()  # 开始检查版本并尝试恢复登录

    # ------------------------------------------------------------------
    @staticmethod  # 更新文案不依赖窗口里的其他设置
    def _copy(widget, source):  # 记住提示原文，再显示当前语言的版本
        widget.setProperty("sourceCopy", source)  # 把原文放到控件自己的属性里
        widget.setText(tr(source))  # 用选中的语言显示这条提示

    def _set_language(self, code):  # 切换登录窗口的显示语言
        self.settings["language"] = code  # 把新选项写到当前设置里
        settings.save(self.settings)  # 下次打开登录页继续用这个语言
        set_language(code)  # 让其他控件也按新语言取文案
        self.setWindowTitle(tr("Yvxin Agent · 登录"))  # 刷新窗口标题
        self.refresh_copy()  # 先更新固定的按钮和标签
        for widget in self.dynamic:  # 再处理登录进度等动态文字
            widget.setText(tr(widget.property("sourceCopy")))  # 从原文重新翻译，不打断当前登录或更新流程

    def _apply_size(self):  # 让登录窗口尽量居中且不超出屏幕
        screen = QApplication.primaryScreen()  # 查看系统主屏幕
        if not screen:  # 系统暂时没提供屏幕信息时
            self.resize(int(920 * self.scale), int(600 * self.scale))  # 用默认宽高乘上用户倍率
            return  # 没有屏幕边界可供居中计算，先到这里
        avail = screen.availableGeometry()  # 取出扣除任务栏后的可用范围
        width = min(max(860, int(avail.width() * 0.44)), 1080)  # 初始宽度在 860 到 1080 像素之间
        height = min(max(560, int(avail.height() * 0.56)), 700)  # 初始高度限制在 560 到 700 像素之间
        # 字号放大后窗口同步放大，避免文字被裁切；但不超出屏幕可用区域
        width = min(int(width * self.scale), avail.width())  # 放大后也不能超出屏幕宽度
        height = min(int(height * self.scale), avail.height())  # 竖向同样限制在可见区域
        self.resize(width, height)  # 设置最终尺寸
        frame = self.frameGeometry()  # 取得包含窗口边框的矩形
        frame.moveCenter(avail.center())  # 让外框中心对准可用区域中心
        self.move(frame.topLeft())  # 按计算好的左上角移动窗口

    def _build_ui(self):  # 把产品介绍和登录操作并排放好
        root = QVBoxLayout(self)  # 创建最外层纵向布局
        root.setContentsMargins(0, 0, 0, 0)  # 让两块背景贴到窗口边缘
        root.setSpacing(0)  # 各区域之间不额外留缝

        body = QHBoxLayout()  # 主体区域按左右顺序排列
        body.setContentsMargins(0, 0, 0, 0)  # 去掉主体周围的默认留白
        body.setSpacing(0)  # 两侧面板直接相邻
        body.addWidget(self._brand_panel(), 42)  # 左侧介绍面板占较小比例
        body.addWidget(self._login_panel(), 58)  # 给右侧登录操作留更多横向空间
        root.addLayout(body)  # 把左右面板装入窗口

    def _brand_panel(self):  # 创建左侧的产品介绍栏
        panel = QFrame()  # 用一个框架承载左栏
        panel.setObjectName("BrandPanel")  # 套用品牌区的背景色
        layout = QVBoxLayout(panel)  # 把图标、标题和介绍从上到下排好
        layout.setContentsMargins(42, 40, 36, 32)  # 给左栏内容预留四周空白
        layout.setSpacing(9)  # 让相邻文字保留适当间距

        icon = QLabel()  # 准备放图标的标签
        pix = QPixmap(str(ICON_PATH))  # 读取应用图标文件
        if not pix.isNull():  # 只有成功解码图片才显示
            icon.setPixmap(pix.scaled(62, 62, Qt.KeepAspectRatio, Qt.SmoothTransformation))  # 按原比例平滑缩到指定范围
        layout.addWidget(icon)  # 把图标放在介绍区最上面

        title = QLabel("Yvxin Agent")  # 显示产品名称
        title.setObjectName("BrandTitle")  # 使用加粗的大标题样式
        layout.addWidget(title)  # 将名称放在图标下方

        version = QLabel(f"V{APP_VERSION}")  # 显示当前安装版本
        version.setObjectName("BrandVersion")  # 版本号使用较小的灰字
        layout.addWidget(version)  # 版本紧跟产品名称
        layout.addSpacing(18)  # 与下方介绍文字稍微隔开

        desc = QLabel("多模型 AI 编程与文件处理智能体。\n让模型真正读取、修改你的项目文件。")  # 用两行说明程序能做什么
        desc.setObjectName("BrandDesc")  # 应用介绍文字样式
        desc.setWordWrap(True)  # 窗口较窄时自动折行
        layout.addWidget(desc)  # 放到版本信息下方
        layout.addSpacing(16)  # 给功能列表留出间隔

        for text in ("·  本地文件读写 / 精确替换", "·  DeepSeek / ChatGPT / Gemini / GLM",  # 先介绍文件操作和可选模型
                     "·  卡密与 API Key 双线路", "·  单账号单设备登录保护"):  # 再介绍使用线路和设备保护
            label = QLabel(text)  # 每个特点单独占一行
            label.setObjectName("Feature")  # 让各条介绍沿用相同字色和字号
            layout.addWidget(label)  # 按列表顺序加入介绍区

        layout.addStretch(1)  # 将底部署名推到面板下方
        copyright_label = QLabel("© 2026 广州市 | 南沙区 | huangyvxin个人版权所有")  # 创建版权署名
        copyright_label.setObjectName("Contact")  # 用较淡的联系方式样式显示
        copyright_label.setWordWrap(True)  # 允许窄屏下分行展示
        layout.addWidget(copyright_label)  # 把署名固定在内容列表之后
        return panel  # 返回组装好的左栏

    def _login_panel(self):  # 创建右侧的登录和更新操作区
        wrapper = QWidget()  # 外层容器承载右侧所有内容
        wrapper.setObjectName("RightPanel")  # 应用登录区的白色背景
        outer = QVBoxLayout(wrapper)  # 按操作顺序纵向排列
        outer.setContentsMargins(48, 40, 48, 32)  # 给两侧文字和按钮保留边距
        outer.setSpacing(0)  # 各段之间的空白按需单独设置

        eyebrow = QLabel("ACCOUNT")  # 在主标题上方加上账号分区标记
        eyebrow.setObjectName("Eyebrow")  # 使用小号字和较宽的字距
        line = QHBoxLayout()  # 把小标题和语言按钮放在同一行
        line.addWidget(eyebrow, 1)  # 给小标题留出剩余宽度
        self.languages = language_buttons(wrapper, line, self._set_language)  # 点击语言选项时立即更新当前窗口
        outer.addLayout(line)  # 把这一行放到登录卡片中
        outer.addSpacing(8)  # 给主标题留一点间隔

        title = QLabel("登录")  # 初始标题显示登录
        self.title = title  # 保留标签，方便检查版本时改标题
        title.setObjectName("LoginTitle")  # 应用登录区的大标题样式
        outer.addWidget(title)  # 将主标题放入布局
        outer.addSpacing(8)  # 和下一行说明稍微隔开

        sub = QLabel("点击下方按钮后，会在系统浏览器中打开登录页。\n登录完成会自动回到这里，无需手动确认。")  # 告诉用户登录将在浏览器中继续
        sub.setObjectName("LoginSub")  # 使用次要说明文字的样式
        self.subtitle = sub  # 检查版本时需要暂时隐藏这段说明
        sub.setWordWrap(True)  # 说明太长时自动换行
        outer.addWidget(sub)  # 放在标题下方
        outer.addSpacing(28)  # 给下方主按钮留出空间

        self.login_btn = QPushButton("打开浏览器登录")  # 创建打开默认浏览器的登录按钮
        self.login_btn.setObjectName("PrimaryBtn")  # 套用主要操作按钮的样式
        self.login_btn.setMinimumHeight(48)  # 保证按钮有足够的点击高度
        self.login_btn.setCursor(Qt.PointingHandCursor)  # 鼠标移上按钮时显示手形
        self.login_btn.clicked.connect(self.start_login)  # 点击时发起新一轮网页登录
        outer.addWidget(self.login_btn)  # 把按钮放在操作说明之后

        self.progress = QProgressBar()  # 登录和更新共用这条进度条
        self.progress.setRange(0, 0)  # 登录等待时没有具体百分比
        self.progress.setTextVisible(False)  # 只画进度，不在条内显示文字
        self.progress.setFixedHeight(5)  # 把进度条限制成细线
        self.progress.hide()  # 没有任务时先隐藏
        outer.addSpacing(14)  # 和上面的按钮错开一点
        outer.addWidget(self.progress)  # 进度条放在主按钮下方

        self.status = QLabel("")  # 预留一行状态或错误提示
        self.status.setObjectName("Status")  # 使用状态文字样式
        self.status.setWordWrap(True)  # 较长的错误提示自动折行
        outer.addSpacing(12)  # 与进度条隔开
        outer.addWidget(self.status)  # 将提示放到进度条下方

        self.update_box = QFrame()  # 单独创建更新提示框
        self.update_box.setObjectName("Update")  # 使用浅绿色底色和圆角
        update_layout = QVBoxLayout(self.update_box)  # 上下排列更新说明和操作按钮
        update_layout.setContentsMargins(12, 10, 12, 10)  # 避免说明贴着框边显示
        update_layout.setSpacing(6)  # 更新说明与按钮靠近一些
        self.update_label = QLabel("")  # 版本检查完成后再填入说明文字
        self.update_label.setWordWrap(True)  # 允许显示长下载地址和错误原因
        update_layout.addWidget(self.update_label)  # 说明文字放在更新框的顶部
        self.update_btn = QPushButton("下载更新")  # 准备下载或重试检查的按钮
        self.update_btn.setObjectName("PrimaryBtn")  # 让更新按钮与登录主按钮样式一致
        self.update_btn.setMinimumHeight(36)  # 保持足够的按钮高度
        self.update_btn.clicked.connect(self._update_action)  # 根据当前状态重新检查或更新
        update_layout.addWidget(self.update_btn)  # 把操作按钮放在版本说明下面
        self.update_box.hide()  # 有新版或检查失败时再显示
        outer.addWidget(self.update_box)  # 加入登录区供后续切换

        outer.addSpacing(18)  # 把操作和使用说明分开
        self.steps = self._steps_box()  # 组装网页登录步骤
        outer.addWidget(self.steps)  # 放到登录按钮和状态提示下方
        outer.addStretch(1)  # 多余空间留给下面的页脚

        footer = QHBoxLayout()  # 用一行放置联系方式
        contact = QLabel("客服邮箱 huangyvxinhuang@gmail.com")  # 告诉用户遇到问题时可以联系谁
        contact.setObjectName("Contact")  # 弱化页脚文字，避免抢占主标题
        footer.addWidget(contact)  # 把邮箱放在页脚左边
        footer.addStretch(1)  # 让剩余空间留在邮箱右侧
        outer.addLayout(footer)  # 把页脚放在登录区底部
        return wrapper  # 返回完整的右侧面板

    def _steps_box(self):  # 展示从浏览器登录到进入客户端的步骤
        box = QFrame()  # 用框架包住全部步骤
        box.setObjectName("Steps")  # 套用步骤卡片背景
        layout = QVBoxLayout(box)  # 每条操作说明独占一行
        layout.setContentsMargins(18, 14, 18, 14)  # 给说明内容留出内边距
        layout.setSpacing(9)  # 分开相邻的操作步骤
        title = QLabel("登录流程")  # 给整组步骤加个标题
        title.setObjectName("StepsTitle")  # 标题比正文稍加粗
        layout.addWidget(title)  # 放在步骤列表前面
        for index, text in enumerate((  # 按顺序为各步骤编号
            "点击按钮，在浏览器中打开登录页",  # 第一步从客户端打开网页
            "使用账号密码或邮箱验证码登录",  # 第二步在网页完成身份验证
            "客户端自动完成授权并进入主界面",  # 第三步回到客户端继续使用
        ), 1):  # 让编号从一开始
            row = QHBoxLayout()  # 用一行摆放编号和说明
            row.setSpacing(10)  # 分隔编号与后面的文字
            number = QLabel(str(index))  # 把序号转成标签文字
            number.setObjectName("StepNum")  # 套用圆形序号样式
            number.setFixedSize(18, 18)  # 固定成正方形，便于显示圆形底色
            number.setAlignment(Qt.AlignCenter)  # 让数字居中
            label = QLabel(text)  # 创建当前步骤的说明标签
            label.setObjectName("StepText")  # 使用步骤正文样式
            row.addWidget(number)  # 先在左边放编号
            row.addWidget(label, 1)  # 右边文字占用剩余宽度
            layout.addLayout(row)  # 把这一行加入步骤列表
        hint = QLabel("还没有账号？在浏览器登录页点击「立即注册」，验证邮箱后即可使用。")  # 给没有账号的用户补充注册入口说明
        hint.setObjectName("StepText")  # 让附加提示和步骤正文保持一致
        hint.setWordWrap(True)  # 允许注册提示自动折行
        layout.addSpacing(2)  # 给补充说明留一点空白
        layout.addWidget(hint)  # 把注册说明放在步骤之后
        return box  # 把流程卡片交给登录面板

    # ------------------------------------------------------------------
    def _api(self) -> ServerAPI:  # 用当前地址和本机凭据构造接口对象
        return ServerAPI(  # 每次按最新配置创建连接
            self.server_url,  # 使用窗口当前选定的服务器
            access_token=registry_store.access_token(),  # 读取已保存的访问令牌
            refresh_token=registry_store.refresh_token(),  # 带上刷新令牌，供会话续期
            device_id=registry_store.device_id(),  # 请求还要标明来自哪台设备
            on_tokens=lambda a, r: registry_store.save_tokens(  # 令牌刷新后把新值写回本机
                a, r, registry_store.get("AccountEmail")),  # 保留与这组令牌对应的邮箱
        )  # 返回可供后台任务使用的客户端

    def _startup_check(self):  # 检查是否需要更新，同时尝试恢复原来的登录
        self._restored = None  # 先清除上一次尝试留下的结果
        self._check_version()  # 先发起版本检查
        if registry_store.remember_login() and registry_store.access_token():  # 只在用户同意记住登录而且已有令牌时恢复
            self.worker_me = MeWorker(self._api())  # 创建后台账号查询任务
            self.worker_me.signals.result.connect(self._on_silent_login)  # 查到账号后暂存登录结果
            self.worker_me.signals.failed.connect(self._on_restore_failed)  # 恢复失败时准备切回手动登录
            QThreadPool.globalInstance().start(self.worker_me)  # 交给线程池，避免界面等待网络

    def _check_version(self):  # 开始一次新的版本检查
        self.version_data = None  # 丢弃上一次拿到的版本信息
        self.version_verified = False  # 检查完成之前暂时禁止登录
        self.update_box.hide()  # 收起旧的更新提示
        self.progress.hide()  # 隐藏可能残留的下载进度
        self._copy(self.title, "检查版本")  # 按当前语言更新标题上的文字
        self.subtitle.hide()  # 先收起手动登录说明
        self.steps.hide()  # 还没到需要展示登录步骤的时候
        self.login_btn.show()  # 借用登录按钮显示检查状态
        self.login_btn.setEnabled(False)  # 检查时不能点击登录
        self._copy(self.login_btn, "正在检查版本…")  # 按当前语言更新登录窗口按钮上的文字
        self._copy(self.status, "")  # 按当前语言更新状态上的文字
        self.worker_version = VersionWorker(self._api())  # 准备向当前服务查询版本
        self.worker_version.signals.result.connect(self._on_version)  # 拿到发行数据后判断是否需要更新
        self.worker_version.signals.failed.connect(self._on_version_failed)  # 出错时显示重新检查入口
        QThreadPool.globalInstance().start(self.worker_version)  # 在后台发出版本请求

    def _on_version(self, data: dict):  # 处理服务端返回的版本信息
        latest = data.get("version", "")  # 取出当前发布的版本号
        if not isinstance(latest, str) or not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,9}){1,3}", latest):  # 只接受由两到四段数字组成的版本号
            self._on_version_failed("版本号无效")  # 格式异常时给用户重试入口
            return  # 不继续比较异常数据
        # 兼容仍以最低版本为准的旧服务端，按数字比较各段版本号。
        def number(version):  # 把点分版本号转换成可逐段比较的数字
            parts = tuple(map(int, version.split(".")))  # 将每一段按整数处理，避免把 10 排在 9 之前
            return parts + (0,) * (4 - len(parts))  # 缺失的末尾段补零，统一比较四段

        self.worker_version = None  # 版本查询任务已经结束
        if data.get("force") or data.get("update_available") or number(latest) > number(APP_VERSION):  # 服务端要求更新或本地落后时进入升级流程
            self.version_data = data  # 保留下载和校验所需的发行信息
            self.login_btn.hide()  # 更新完成前隐藏登录按钮
            self._copy(self.title, "应用更新")  # 按当前语言更新标题上的文字
            self._copy(self.update_label,  # 按当前语言更新update_label上的文字
                f"v{APP_VERSION}  →  v{latest}\n\n更新后即可继续使用。安装完成后将自动打开应用。")  # 并列当前版本和可更新的版本，方便核对
            self._copy(self.update_btn, "立即更新")  # 按当前语言更新update_btn上的文字
            self.update_box.show()  # 把更新提示呈现给用户
            return  # 停在这里等待用户更新
        self.version_data = data  # 记下已经确认可用的发行版本
        self.version_verified = True  # 允许继续登录流程
        self._copy(self.title, "登录")  # 按当前语言更新标题上的文字
        self.subtitle.show()  # 重新显示浏览器登录说明
        self.steps.show()  # 展开登录流程卡片
        self.progress.setRange(0, 0)  # 把进度条重置为等待模式
        self._finish_startup()  # 结合账号恢复结果决定下一步

    def _on_version_failed(self, message: str):  # 查询版本失败时显示重试入口
        self.worker_version = None  # 标记本轮查询已经结束
        self.login_btn.hide()  # 版本未确认时不显示登录入口
        self._copy(self.update_label,  # 按当前语言更新update_label上的文字
            f"无法验证发行版本。请检查网络和服务地址。\n{self.server_url}\n"  # 显示实际请求的服务器，方便核对
            "按 Ctrl+Shift+S 修改服务器地址。")  # 说明怎样打开服务地址设置
        self._copy(self.update_btn, "重新检查版本")  # 按当前语言更新update_btn上的文字
        self.update_box.show()  # 显示包含重试按钮的面板

    def _update_action(self):  # 根据版本信息决定重查还是开始下载
        if self.download or self._closed:  # 已经在下载或者窗口已关时
            return  # 忽略重复点击
        if self.version_data is None:  # 上次没有取得有效的版本信息时
            self._check_version()  # 重新向服务器查询
            return  # 先等查询结束再下载
        self.update_btn.setEnabled(False)  # 开始更新后防止连续点击
        self._copy(self.update_btn, "正在更新…")  # 按当前语言更新update_btn上的文字
        self.progress.show()  # 显示下载进度条
        self._download_progress(-1, "正在准备更新…")  # 还不知道总大小时先显示等待动画
        self.download = UpdateDownload(self.server_url, self.version_data)  # 创建与当前发行版本对应的下载任务
        self.download.signals.progress.connect(self._download_progress)  # 每次收到进度都更新界面
        self.download.signals.failed.connect(self._update_failed)  # 出错时恢复重试入口
        self.download.signals.ready.connect(self._install_update)  # 下载校验完成后再启动安装
        QThreadPool.globalInstance().start(self.download)  # 让后台线程处理下载

    def _download_progress(self, percent, message):  # 把下载任务的状态显示在窗口里
        self.progress.setRange(0, 100 if percent >= 0 else 0)  # 知道百分比时显示进度，否则显示等待动画
        self.progress.setValue(max(0, percent))  # 避免把表示未知进度的负数显示出来
        self._copy(self.status, message)  # 按当前语言更新状态上的文字

    def _update_failed(self, message):  # 处理下载、校验或启动更新时的失败
        self.download = None  # 释放本次下载任务的引用
        self.version_data = None  # 下次重试时重新获取发行信息
        self.progress.hide()  # 收起未完成的进度条
        self._copy(self.status, message)  # 按当前语言更新状态上的文字
        self._copy(self.update_btn, "重新检查版本")  # 按当前语言更新update_btn上的文字
        self.update_btn.setEnabled(True)  # 允许用户再试一次

    def _install_update(self, setup):  # 启动校验过的安装包
        if self._closed:  # 如果下载结束前用户已关闭窗口
            return  # 不再请求系统安装授权
        self._download_progress(100, "校验通过，请确认 Windows 安装授权。")  # 显示校验完成，并提示确认系统授权
        self.status.repaint()  # 在系统弹窗出现前先刷新状态文字
        try:  # 尝试启动系统安装流程
            start_update(setup, self.version_data["version"])  # 传入本地安装包路径和目标版本号
        except (ValueError, OSError) as exc:  # 捕捉参数异常和系统拒绝启动等错误
            self._update_failed("已取消安装。" if getattr(exc, "winerror", None) == 1223 else str(exc))  # 系统错误 1223 表示用户取消了授权
            return  # 失败时保留窗口，允许用户重试
        self.close()  # 安装器成功启动后关闭登录窗口

    def _restore_ui(self):  # 恢复到可以发起新登录的状态
        self.progress.hide()  # 关闭等待动画
        self._copy(self.login_btn, "打开浏览器登录")  # 按当前语言更新登录窗口按钮上的文字
        self.login_btn.setEnabled(True)  # 控制登录窗口按钮是否可以操作
        self._copy(self.status, "")  # 按当前语言更新状态上的文字

    def _on_silent_login(self, payload: dict):  # 后台已经恢复出上次登录的账号
        self._restored = payload  # 先保留账号结果，等待版本检查
        self.worker_me = None  # 标记账号查询已结束
        self._finish_startup()  # 检查现在能否进入主窗口

    def _on_restore_failed(self, message):  # 自动恢复未能完成时交回启动流程
        self.worker_me = None  # 不再等待账号查询
        self._finish_startup()  # 版本通过后可以改用手动登录

    def _finish_startup(self):  # 合并版本检查与账号恢复两个异步结果
        # 两个请求可按任意顺序返回，只有校验成功才开放两个登录入口。
        if self._closed or not self.version_verified:  # 关窗或版本尚未通过时都不进入主窗口
            return  # 等待有效的版本结果
        if self.worker_me:  # 账号查询还在进行时
            self._copy(self.login_btn, "正在恢复上次登录…")  # 按当前语言更新登录窗口按钮上的文字
        elif self._restored:  # 已有恢复成功的账号资料时
            self.login_success.emit(self._restored, self._api())  # 把资料和可用的客户端交给主窗口
        else:  # 本机没有可恢复的登录时
            self._restore_ui()  # 重置手动登录按钮
            self.login_btn.show()  # 向用户显示浏览器登录入口

    # ------------------------------------------------------------------
    def _server_settings(self):  # 手动切换客户端连接的服务器
        if self.worker_version or self.worker_me or self.download:  # 正在查询或下载时暂时不能切换地址
            return  # 避免同一任务混用两台服务器
        url, ok = QInputDialog.getText(  # 弹出地址输入框
            self, tr("服务器设置"), tr("服务器地址（仅内网调试使用）："), text=self.server_url)  # 打开服务地址输入框，沿用当前语言
        if not ok:  # 用户取消输入时
            return  # 保留原来地址
        url = url.strip().rstrip("/")  # 去掉首尾空白和末尾多余斜杠
        if not url.startswith(("http://", "https://")):  # 检查是否带有支持的协议前缀
            QMessageBox.warning(self, tr("地址错误"), tr("服务器地址必须以 http:// 或 https:// 开头"))  # 用弹窗说明地址不符合要求的原因
            return  # 格式不符时不写设置
        self._discard_poll()  # 终止旧服务器上的登录轮询
        self._restore_ui()  # 清除旧的等待状态
        self.server_url = url  # 当前窗口立即使用新地址
        self.settings["server_url"] = url  # 将新地址写入待保存的设置
        self.settings["server_override"] = url != settings.DEFAULTS["server_url"]  # 记住用户是否覆盖了打包时的默认地址
        settings.save(self.settings)  # 保存到本机供下次启动使用
        self._copy(self.status, "服务器地址已更新")  # 按当前语言更新状态上的文字
        self._startup_check()  # 更换服务器后要重新核对版本和登录态

    # 打开带设备挑战参数的网页登录页，同时启动票据轮询。
    def start_login(self):  # 从客户端发起一次新的网页登录
        if self._closed or not self.version_verified or not self.login_btn.isEnabled():  # 确认窗口有效、版本通过且登录按钮可用
            return  # 状态不合适就忽略这次调用
        challenge = secrets.token_urlsafe(32)  # 生成本轮轮询和兑换共用的随机串
        state = secrets.token_urlsafe(12)  # 让这次网页登录拥有独立的状态值
        device_id = registry_store.device_id()  # 读取当前电脑的设备标识
        device_name = registry_store.device_name()  # 读取网页上显示的设备名

        login_url = (  # 把本次登录所需信息拼成浏览器地址
            f"{self.server_url}/login?device_id={quote(device_id)}"  # 在登录入口附上编码后的设备标识
            f"&challenge={quote(challenge)}"  # 加上本轮随机串，便于客户端取回票据
            f"&state={quote(state)}"  # 把网页状态参数也编码后传递
            f"&device_name={quote(device_name)}"  # 设备名可能包含中文和空格，也要编码
        )  # 登录链接到这里组装完成
        if not QDesktopServices.openUrl(QUrl(login_url)):  # 请系统默认浏览器打开链接并检查结果
            self._copy(self.status, "无法打开默认浏览器，请重试。")  # 按当前语言更新状态上的文字
            return  # 网页没打开就不启动后台轮询

        self._copy(self.login_btn, "等待登录…")  # 按当前语言更新登录窗口按钮上的文字
        self.login_btn.setEnabled(False)  # 防止同时打开多个登录流程
        self.progress.show()  # 显示等待动画
        self._copy(self.status, "请在浏览器中完成登录。")  # 按当前语言更新状态上的文字
        self.poll_worker = PollWorker(self._api(), challenge, device_name)  # 让后台任务轮询并兑换本次登录票据
        signals = self.poll_worker.signals  # 集中取得这个任务发出的信号
        signals.update_required.connect(self._on_release_changed)  # 登录期间有新版本就重新检查
        signals.status.connect(self._on_redeeming)  # 兑换票据时更新授权进度
        signals.success.connect(self._on_poll_success)  # 成功后保存令牌并通知主窗口
        signals.failed.connect(self._on_poll_failed)  # 登录未完成时允许重新发起
        QThreadPool.globalInstance().start(self.poll_worker)  # 启动后台轮询，保持界面可操作

    def _discard_poll(self):  # 放弃当前轮询，不再接收它的结果
        if self.poll_worker:  # 只有已有任务时才需要取消
            self.poll_worker.cancel_pending()  # 通知任务停止等待后续票据
            self.poll_worker = None  # 移除当前引用，让迟来的信号失效

    def _is_current_poll(self):  # 判断信号是否来自正在等待的那一轮登录
        return self.poll_worker is not None and self.sender() is self.poll_worker.signals  # 同时核对任务仍存在、发送对象也一致

    def _on_redeeming(self, message):  # 在网页验证通过后展示票据兑换进度
        if self._is_current_poll():  # 只更新当前轮次的界面
            self._copy(self.login_btn, "正在授权…")  # 按当前语言更新登录窗口按钮上的文字
            self._copy(self.status, message)  # 按当前语言更新状态上的文字

    # 收到可兑换登录结果后通知应用控制器切换主窗口。
    def _on_poll_success(self, data: dict):  # 处理浏览器授权完成后的账号数据
        if not self.version_verified or not self._is_current_poll():  # 版本变了或结果来自旧轮询时
            return  # 忽略这次过期的登录结果
        self.poll_worker = None  # 本轮登录完成，不再接收重复结果
        self.progress.hide()  # 关闭等待动画
        registry_store.save_tokens(  # 把登录凭据存到本机
            data["access_token"], data["refresh_token"], data["account"]["email"])  # 同时保存两种令牌和对应邮箱
        self.login_success.emit(data, self._api())  # 用最新令牌创建接口对象并通知主窗口

    def _on_poll_failed(self, message: str):  # 登录未完成时给用户重新操作的机会
        if not self._is_current_poll():  # 检查失败信号是否属于已经丢弃的请求
            return  # 旧请求不能干扰新一轮登录
        self.poll_worker = None  # 结束当前轮询状态
        self._restore_ui()  # 让登录按钮恢复可用
        self._copy(self.status, message)  # 按当前语言更新状态上的文字

    def _on_release_changed(self):  # 登录过程中发现服务器发布了新版本
        # 在用户填写网页表单期间可能发布了新版本。
        if self._is_current_poll():  # 只理会当前登录任务的提醒
            self.poll_worker = None  # 终止这轮登录的结果处理
            self.progress.hide()  # 收起等待授权的进度条
            self._check_version()  # 重新确定当前客户端能否继续登录

    def closeEvent(self, event):  # 关闭窗口时取消仍在等待的操作
        self._closed = True  # 让后续回调知道窗口已经关闭
        if self.download:  # 如果还在下载更新
            self.download.cancelled.set()  # 通知下载任务尽快停止
        self.version_verified = False  # 不再允许迟到的登录结果通过
        self._discard_poll()  # 取消尚未结束的票据轮询
        super().closeEvent(event)  # 把最后的关窗处理交还 Qt
