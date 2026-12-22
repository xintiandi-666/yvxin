"""项目目录、会话分组和工作台菜单。"""  # 把项目目录、会话列表和菜单放在一起管理

import os  # 读取系统目录和环境设置
from pathlib import Path  # 拼接本机的文件和目录路径

from ..i18n import english, tr  # 按当前界面语言显示提示
from PyQt5.QtCore import Qt, QSize, pyqtSignal  # 使用界面事件、信号和定时器等基础功能
from PyQt5.QtGui import QIcon  # 加载窗口图标
from PyQt5.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,  # 准备这个窗口需要的
                             QListWidgetItem, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget)  # 补齐界面要用的 QListWidgetItem 等 Qt 组件

from .sidebar_icons import sidebar_pixmap  # 按当前主题绘制侧栏图标
from .styles import palette  # 沿用主界面的配色和字号


def icon(name, theme, role="text"):  # 用当前主题颜色生成菜单图标
    return QIcon(sidebar_pixmap(name, palette(theme)[role], 18))  # 把绘制好的位图交给菜单作为图标


class RoundedMenu(QMenu):  # 给项目和会话菜单共用一套圆角外观
    def __init__(self, parent, theme, title=""):  # 准备弹出菜单并记录当前主题
        super().__init__(title, parent)  # 让 Qt 继续处理原本的 __init__ 事件
        self.theme = theme  # 子菜单也会沿用这里保存的主题
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)  # 给当前窗口调整窗口显示方式
        self.setAttribute(Qt.WA_TranslucentBackground)  # 给当前窗口调整控件的显示或事件属性
        self.setMinimumWidth(188)  # 给当前窗口限制最小宽度 188

    def option(self, name, text, role="text"):  # 给菜单添加带图标的选项
        return self.addAction(icon(name, self.theme, role), text)  # 把图标和文字放到同一个操作入口里

    def submenu(self, name, text):  # 在当前菜单下面再展开一组选项
        menu = RoundedMenu(self, self.theme, text)  # 按当前主题准备弹出菜单
        menu.setIcon(icon(name, self.theme))  # 给菜单设置图标
        self.addMenu(menu)  # 把新菜单挂到当前菜单下
        return menu  # 返回子菜单，调用方可以接着添加选项


def chat_title(item):  # 区分默认会话名和用户自定义的标题
    title = item.get("title")  # 读取“title”的当前值
    empty = item.get("empty", not item.get("messages") and not item.get("renamed"))  # 读取“empty”的当前值
    if not title or (empty and title == "新对话"):  # 空会话不需要拿占位标题当作正式名称
        return tr("新对话")  # 空白会话用当前语言显示新对话
    if title == "未命名对话" and not item.get("renamed"):  # 只翻译系统给的默认名，保留用户输入的名称
        return tr(title)  # 系统生成的未命名标题允许随语言切换
    return title  # 用户自己改过的标题保持原样


def project_paths(settings, items=()):  # 合并设置和历史会话中出现过的项目目录
    # 老版本只保存最近目录。不要把默认的用户主目录自动变成项目。
    paths = settings.get("projects")  # 读取“projects”的当前值
    if not isinstance(paths, list):  # 旧版本可能存下了其他类型的目录配置
        recent = settings.get("recent_workdirs")  # 兼容旧设置里保存的最近工作目录
        paths = [settings.get("working_dir"), *(recent if isinstance(recent, list) else [])]  # 读出当前工作目录
        paths = [p for p in paths if isinstance(p, str) and Path(p) != Path.home()]  # 只保留能当作项目目录的记录
    result = {}  # 先留出位置存放结果
    for value in [*paths, *(s.get("working_dir") for s in items)]:  # 先看已保存的项目，再补上历史会话中的目录
        if isinstance(value, str) and Path(value).is_absolute():  # 只收录非空且尚未出现过的路径
            result.setdefault(Path(value), str(Path(value)))  # 同一个目录只记录第一次遇到的写法
    return list(result.values())  # 保持原有次序，把合并后的路径交给侧栏


def project_name(settings, path):  # 侧栏优先显示目录最后一段名称
    return settings.get("project_names", {}).get(path) or Path(path).name or path  # 优先使用项目别名，没设置时显示文件夹名


def create_directory(name):  # 先检查项目名称，再在选定位置建目录
    if (not name or name in (".", "..") or name.endswith(".")  # 检查名称，避免通过名称跳出指定目录
            or any(ch in '<>:"/\\|?*' or ord(ch) < 32 for ch in name)  # 拒绝 Windows 文件名不允许的字符
            or os.path.isreserved(name)):  # 系统保留名称也不能当项目名
        raise ValueError(tr("请填写有效的项目名称，不要包含路径或特殊字符。"))  # 停止这次操作并说明失败的原因
    path = Path.home() / name  # 默认在当前用户的主目录下建项目
    try:  # 尝试在用户主目录下创建项目
        path.mkdir()  # 在临时目录里建好测试文件夹
    except FileExistsError:  # 遇到 FileExistsError 时在这里处理
        raise ValueError(tr("该名称已存在。要使用已有文件夹，请点击「添加」。")) from None  # 停止这次操作并说明失败的原因
    return str(path)  # 把新建文件夹的完整路径返回给主窗口


class NameForm(QWidget):  # 新建项目和修改名称共用这张表单
    """创建项目时可以使用已有文件夹，重命名对话时仅显示名称输入。"""  # 新建项目要选目录，改会话标题只需填名称
    cancelled = pyqtSignal()  # 声明取消信号，方便窗口之间传递事件
    submitted = pyqtSignal(str, str)  # 声明提交信号，方便窗口之间传递事件

    def __init__(self, theme, title, value="", project=False):  # 按当前用途显示名称和目录选项
        super().__init__()  # 先让父类完成基础初始化
        self.setObjectName("NameForm")  # 给当前窗口指定样式表使用的控件名
        self.project = project  # 记住当前表单是创建项目还是修改名称
        self.source = ""  # 清空来源
        layout = QVBoxLayout(self)  # 让布局里的内容从上到下排列
        layout.setContentsMargins(2, 0, 2, 4)  # 按左、上、右、下的顺序设置布局的留白
        layout.setSpacing(14)  # 给布局设置相邻控件的间距 14
        top = QHBoxLayout()  # 把顶部区域里的内容横向排开
        heading = QLabel(title)  # 给栏目标题准备一个文字标签
        heading.setObjectName("OverlayTitle")  # 给栏目标题指定样式表使用的控件名
        top.addWidget(heading, 1)  # 把栏目标题放进顶部区域
        close = QPushButton("×")  # 创建“×”按钮
        close.setObjectName("CloseForm")  # 给关闭按钮指定样式表使用的控件名
        close.setAccessibleName(tr("关闭"))  # 给关闭按钮设置读屏名称
        close.clicked.connect(self.cancelled)  # 点击关闭按钮时调用 cancelled
        top.addWidget(close)  # 把关闭按钮放进顶部区域
        layout.addLayout(top)  # 把顶部区域这一组放进布局
        self.name = QLineEdit(value)  # 创建用来填写名称的输入框
        self.name.setMaxLength(100)  # 给名称限制可输入的字符数 100
        self.name.setPlaceholderText(tr("项目名称") if project else tr("对话名称"))  # 给名称设置输入前的提示
        self.name.addAction(icon("folder" if project else "edit", theme), QLineEdit.LeadingPosition)  # 给名称添加菜单入口
        self.name.returnPressed.connect(self.submit)  # 在名称框里按回车也能提交
        layout.addWidget(self.name)  # 把名称放进布局
        if project:  # 只有新建项目才需要显示保存位置
            layout.addWidget(QLabel(tr("源文件夹")))  # 把QLabel放进布局
            card = QFrame()  # 给卡片准备单独的显示区域
            card.setObjectName("SourceCard")  # 给卡片指定样式表使用的控件名
            col = QVBoxLayout(card)  # 让纵向布局里的内容从上到下排列
            col.setContentsMargins(14, 18, 14, 18)  # 按左、上、右、下的顺序设置纵向布局的留白
            col.setSpacing(10)  # 给纵向布局设置相邻控件的间距 10
            self.location = QLabel()  # 给保存位置准备一个文字标签
            self.location.setTextFormat(Qt.PlainText)  # 给保存位置指定文字的解析方式
            self.location.setObjectName("OverlayBody")  # 给保存位置指定样式表使用的控件名
            self.location.setAlignment(Qt.AlignCenter)  # 给保存位置调整对齐方式
            col.addWidget(self.location)  # 把保存位置放进纵向布局
            self.browse = QPushButton(icon("folderplus", theme), tr("添加"))  # 创建“folderplus”按钮
            self.browse.setObjectName("BrowseFolder")  # 给浏览按钮指定样式表使用的控件名
            self.browse.clicked.connect(self.pick)  # 点击浏览按钮时调用 pick
            col.addWidget(self.browse, 0, Qt.AlignHCenter)  # 把浏览按钮放进纵向布局
            layout.addWidget(card)  # 把卡片放进布局
            self.name.textChanged.connect(self.refresh)  # 修改名称时调用 refresh
        self.error = QLabel()  # 给错误提示准备一个文字标签
        self.error.setObjectName("FormError")  # 给错误提示指定样式表使用的控件名
        self.error.setWordWrap(True)  # 给错误提示允许长文字自动换行
        self.error.hide()  # 收起错误提示
        layout.addWidget(self.error)  # 把错误提示放进布局
        actions = QHBoxLayout()  # 把操作列表里的内容横向排开
        actions.addStretch(1)  # 让弹性空白占用操作列表里剩余的位置
        cancel = QPushButton(tr("取消"))  # 创建“取消”按钮
        cancel.setObjectName("Ghost")  # 给取消按钮指定样式表使用的控件名
        cancel.clicked.connect(self.cancelled)  # 点击取消按钮时调用 cancelled
        actions.addWidget(cancel)  # 把取消按钮放进操作列表
        self.confirm = QPushButton(tr("创建项目") if project else tr("保存"))  # 创建“创建项目”按钮
        self.confirm.setObjectName("Primary")  # 给确认按钮指定样式表使用的控件名
        self.confirm.clicked.connect(self.submit)  # 点击确认按钮时调用 submit
        actions.addWidget(self.confirm)  # 把确认按钮放进操作列表
        layout.addLayout(actions)  # 把操作列表这一组放进布局
        if project:  # 创建项目时先预览目标路径
            self.refresh()  # 刷新当前窗口

    def refresh(self):  # 输入变化时更新目标位置和按钮文字
        dest = self.source or str(Path.home() / (self.name.text().strip() or tr("项目名称")))  # 优先预览选中的目录，否则按名称推算新路径
        text = (tr("使用已有文件夹  ") if self.source else tr("新建于  ")) + dest  # 说明将使用已有文件夹还是新建项目
        self.location.setText(self.location.fontMetrics().elidedText(text, Qt.ElideMiddle, 415))  # 更新保存位置上显示的文字
        self.location.setToolTip(dest)  # 给保存位置设置鼠标悬停提示
        self.browse.setText(tr("移除选择") if self.source else tr("添加文件夹"))  # 让浏览按钮显示“移除选择”
        self.confirm.setText(tr("添加项目") if self.source else tr("创建项目"))  # 让确认按钮显示“添加项目”

    def pick(self):  # 让用户直接选一个已经存在的项目
        if self.source:  # 已选了文件夹时允许重新选择
            self.source = ""  # 清空来源
        else:  # 从已有目录中选择项目
            self.source = QFileDialog.getExistingDirectory(self, tr("添加已有文件夹"), str(Path.home()))  # 让用户在本机选择要使用的文件夹
            if self.source and not self.name.text().strip():  # 用户没填项目名时可以从目录名带出
                self.name.setText(Path(self.source).name or self.source)  # 更新名称上显示的文字
        self.refresh()  # 刷新当前窗口

    def submit(self):  # 确认名称和目录合法后通知主窗口
        name = self.name.text().strip()  # 去掉名称前后多余的空白
        try:  # 创建前检查名称和路径能不能用
            if not name:  # 名称不能为空
                raise ValueError(tr("请输入名称"))  # 停止这次操作并说明“请输入名称”
            path = self.source  # 先记下当前的来源
            if self.project:  # 只有项目表单涉及实际目录
                if path and not Path(path).is_dir():  # 提交前确认选中的文件夹仍然存在
                    raise ValueError(tr("文件夹不存在，请重新选择。"))  # 停止这次操作并说明“文件夹不存在，请重新选择。”
                if not path:  # 没选现有目录时才创建新目录
                    path = create_directory(name)  # 按刚才确认的名称创建项目文件夹
        except (OSError, ValueError) as exc:  # 遇到 (OSError, ValueError) 时在这里处理
            self.error.setText(str(exc))  # 更新错误提示上显示的文字
            self.error.show()  # 显示错误提示
            return  # 输入有问题时保留表单，不提交项目
        self.submitted.emit(name, path)  # 通知监听提交信号的窗口更新状态


class ElidedLabel(QLabel):  # 空间不足时缩短显示，保留完整原文
    def __init__(self, text):  # 保存原始文字，方便窗口变宽后恢复
        super().__init__(text)  # 让 Qt 继续处理原本的 __init__ 事件
        self.setTextFormat(Qt.PlainText)  # 给当前窗口指定文字的解析方式
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)  # 给当前窗口设置窗口缩放时的伸缩方式
        self.setToolTip(text)  # 给当前窗口设置鼠标悬停提示
        self.setAccessibleName(text)  # 给当前窗口设置读屏名称

    def resizeEvent(self, event):  # 窗口宽度改变后重新计算能放下的文字
        super().resizeEvent(event)  # 让 Qt 继续处理原本的 resizeEvent 事件
        super().setText(self.fontMetrics().elidedText(self.accessibleName(), Qt.ElideRight, self.width()))  # 让 Qt 继续处理原本的 setText 事件

    def setText(self, text):  # 记下完整内容，再按可用宽度显示
        self.setToolTip(text)  # 给当前窗口设置鼠标悬停提示
        self.setAccessibleName(text)  # 给当前窗口设置读屏名称
        super().setText(self.fontMetrics().elidedText(text, Qt.ElideRight, self.width()))  # 让 Qt 继续处理原本的 setText 事件


class SessionList(QListWidget):  # 按项目分组显示本机的会话
    """目录行只负责展开和折叠，切换会话由子行触发。"""  # 点项目名只收起或展开列表，点下面的会话才会切换
    selected = pyqtSignal(str)  # 声明选中项，方便窗口之间传递事件
    collapsed = pyqtSignal(list)  # 声明收起状态，方便窗口之间传递事件
    project_menu = pyqtSignal(str, object)  # 声明项目菜单，方便窗口之间传递事件

    def __init__(self):  # 准备会话滚动区和项目折叠状态
        super().__init__()  # 先让父类完成基础初始化
        self.setObjectName("Sessions")  # 给当前窗口指定样式表使用的控件名
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # 给当前窗口设置水平滚动条的显示时机
        self.setVerticalScrollMode(self.ScrollPerPixel)  # 用像素滚动，长列表也能平滑移动
        self.setContextMenuPolicy(Qt.CustomContextMenu)  # 右键由会话列表自己决定展示哪些操作
        self.currentItemChanged.connect(self._selection)  # 选中条目变化时检查是否要切换会话
        self.groups = {}  # 清空分组列表
        self.folds = set()  # 初始时没有收起的项目

    def _selection(self, item, previous):  # 切换高亮到用户选中的会话
        if item and item.data(Qt.UserRole):  # 只对带有会话编号的列表行触发选择
            self.selected.emit(item.data(Qt.UserRole))  # 通知监听选中项的窗口更新状态

    def mousePressEvent(self, event):  # 处理鼠标点击列表的操作
        # 右键操作其他会话时不要切走当前会话或清空正在编辑的消息。
        if event.button() == Qt.RightButton:  # 判断是否要弹出右键菜单
            event.accept()  # 确认event
            return  # 点击已处理，不再触发默认的选中操作
        super().mousePressEvent(event)  # 让 Qt 继续处理原本的 mousePressEvent 事件

    def _row(self, widget, sid=None):  # 创建一行并记住对应的会话编号
        item = QListWidgetItem()  # 准备一个新的列表行
        item.setSizeHint(QSize(0, self.row_height))  # 按当前缩放比例留足这一行的高度
        if sid:  # 项目标题行没有会话编号
            item.setData(Qt.UserRole, sid)  # 行内保存真实编号，避免同名会话选错
        else:  # 没有会话编号的行只用来展示分组
            item.setFlags(Qt.ItemIsEnabled)  # 没有会话编号的行只显示标题，不参与选择
        self.addItem(item)  # 把占位行插到列表末尾
        self.setItemWidget(item, widget)  # 把排好版的控件安放在这一行里
        return item  # 把行对象交回去，供项目分组管理

    def _group(self, path, name):  # 给每个项目准备可折叠的标题栏
        button = QPushButton()  # 创建按钮
        button.setObjectName("DirectoryButton")  # 给按钮指定样式表使用的控件名
        button.setToolTip(path)  # 给按钮设置鼠标悬停提示
        button.setAccessibleName(name)  # 给按钮设置读屏名称
        button.setCursor(Qt.PointingHandCursor)  # 给按钮设置鼠标移入时的光标
        line = QHBoxLayout(button)  # 把这一行里的内容横向排开
        line.setContentsMargins(8, 0, 8, 0)  # 按左、上、右、下的顺序设置这一行的留白
        line.setSpacing(7)  # 给这一行设置相邻控件的间距 7
        folder = QLabel()  # 给文件夹准备一个文字标签
        arrow = QLabel()  # 给展开箭头准备一个文字标签
        for child in (folder, ElidedLabel(name), arrow):  # 让整行里的图标和文字都把事件交给外层
            child.setAttribute(Qt.WA_TransparentForMouseEvents)  # 给child调整控件的显示或事件属性
            line.addWidget(child, int(isinstance(child, ElidedLabel)))  # 把child放进这一行
        button.clicked.connect(lambda: self.toggle(path))  # 点击项目名时切换这个分组的展开状态
        button.setContextMenuPolicy(Qt.CustomContextMenu)  # 项目标题使用单独的右键菜单
        button.customContextMenuRequested.connect(  # 右键点击项目名时把位置传给菜单
            lambda pos: self.project_menu.emit(path, button.mapToGlobal(pos)))  # 弹出菜单时一起传递项目目录和屏幕位置
        self._row(button)  # 把这项资料放进对应的设置行
        self.groups[path] = (button, folder, arrow, [])  # 记下标题、文件夹、箭头和子会话，便于整组更新

    def toggle(self, path):  # 展开或收起指定目录下的会话
        self.folds.symmetric_difference_update([path])  # 只切换当前路径在折叠集合里的状态
        self._sync_group(path)  # 立刻把最新的展开状态显示出来
        self.collapsed.emit(sorted(self.folds))  # 通知监听收起状态的窗口更新状态

    def _sync_group(self, path):  # 让箭头、文件夹图标和会话列表保持一致
        button, folder, arrow, children = self.groups[path]  # 取出该目录对应的标题和子会话
        folded = path in self.folds  # 检查这个项目现在是否收起
        button.setAccessibleDescription(tr("展开") if folded else tr("收起"))  # 让读屏软件也能知道项目是展开还是折叠
        folder.setPixmap(sidebar_pixmap("folder" if folded else "open",  # 给文件夹显示准备好的图片
                                        palette(self.theme)["folder_icon"], self.size_px))  # 按当前主题给目录图标着色
        arrow.setPixmap(sidebar_pixmap("right" if folded else "down",  # 给展开箭头显示准备好的图片
                                       palette(self.theme)["muted"], self.size_px))  # 箭头使用较淡的颜色，避免盖过项目名称
        for child in children:  # 展开或收起时同步每条子会话的可见性
            child.setHidden(folded)  # 子会话跟着所属项目一起显示或隐藏

    def populate(self, settings, items, active, theme, factor, date_label):  # 根据最新的会话索引重新生成各个分组
        scroll = self.verticalScrollBar().value()  # 刷新列表前记住用户刚才看到的位置
        self.blockSignals(True)  # 重建列表时暂时不触发会话切换
        self.clear()  # 清空当前窗口
        self.groups = {}  # 清空分组列表
        self.theme = theme  # 用当前窗口的主题重新绘制会话行
        self.row_height = round(38 * factor)  # 按缩放比例把行高取整到像素
        self.size_px = round(17 * factor)  # 按缩放比例把图标尺寸取整到像素
        self.folds = set(settings.get("collapsed_projects", []))  # 从本机偏好里恢复折叠的项目
        groups = {Path(p): [] for p in project_paths(settings, items)}  # 先给每个已知项目保留一组，即使暂时没有会话
        chats = []  # 先留出位置存放普通对话列表
        for item in items:  # 遍历会话索引，先按工作目录分组
            path = item.get("working_dir")  # 按会话里保存的工作目录分组
            if path:  # 有项目路径的会话归到对应文件夹
                groups[Path(path)].append(item)  # 把会话放进对应项目的列表里
            else:  # 没有项目目录的会话放进普通对话列表
                chats.append(item)  # 把列表项追加到普通对话列表末尾
        current = None  # 先清空这轮要恢复选中的会话行
        for root, entries in [*groups.items(), (None, chats)]:  # 依次放置项目分组和没有工作目录的普通对话
            if root:  # 项目组比普通聊天多一个可折叠的目录标题
                path = str(root)  # 把路径转成文字
                self._group(path, project_name(settings, path))  # 用项目名称和完整路径创建分组标题
            else:  # 最后列出未绑定项目的对话和数量
                header = QLabel(f"Chats ({len(chats)})" if english() else f"对话 ({len(chats)})")  # 给标题栏准备一个文字标签
                header.setObjectName("SectionTitle")  # 给标题栏指定样式表使用的控件名
                header.setMargin(8)  # 标题四周留出少量空白
                section = QWidget()  # 用一个容器装下当前栏目
                line = QHBoxLayout(section)  # 把这一行里的内容横向排开
                line.setContentsMargins(8, 0, 0, 0)  # 按左、上、右、下的顺序设置这一行的留白
                line.setSpacing(0)  # 给这一行设置相邻控件的间距 0
                symbol = QLabel()  # 给图标名称准备一个文字标签
                symbol.setPixmap(sidebar_pixmap("chats", palette(theme)["muted"], self.size_px))  # 给图标名称显示准备好的图片
                line.addWidget(symbol)  # 把图标名称放进这一行
                line.addWidget(header, 1)  # 把标题栏放进这一行
                self._row(section)  # 把这项资料放进对应的设置行
            for item in sorted(entries, key=lambda i: not i.get("pinned")):  # 置顶记录优先，组内再按原顺序显示
                row = QWidget()  # 用一个容器装下当前行
                row.setAttribute(Qt.WA_TransparentForMouseEvents)  # 给当前行调整控件的显示或事件属性
                layout = QHBoxLayout(row)  # 把布局里的内容横向排开
                layout.setContentsMargins(26 if root else 10, 0, 8, 0)  # 按左、上、右、下的顺序设置布局的留白
                if item.get("pinned"):  # 只有置顶的会话才显示图钉
                    pin = QLabel()  # 给置顶标记准备一个文字标签
                    pin.setPixmap(sidebar_pixmap("pin", palette(theme)["muted"], self.size_px))  # 给置顶标记显示准备好的图片
                    layout.addWidget(pin)  # 把置顶标记放进布局
                title = ElidedLabel(chat_title(item))  # 窄侧栏只省略显示文字，完整标题仍然保留
                title.setObjectName("SessionTitle")  # 给标题指定样式表使用的控件名
                date = QLabel(date_label(item["updated_at"]))  # 给日期准备一个文字标签
                date.setObjectName("SessionDate")  # 给日期指定样式表使用的控件名
                layout.addWidget(title, 1)  # 把标题放进布局
                layout.addWidget(date)  # 把日期放进布局
                entry = self._row(row, item["id"])  # 创建会话行时把真实编号一并保存
                entry.setToolTip(chat_title(item))  # 给会话条目设置鼠标悬停提示
                if root:  # 项目下的每行都参与折叠
                    self.groups[path][-1].append(entry)  # 将这一行登记到所属项目中
                if active == item["id"]:  # 找回原来选中的那条会话
                    current = entry  # 记下重建后要恢复选中的行
            if root:  # 保存当前项目的标题和子项，方便稍后展开
                self._sync_group(path)  # 分组创建完后再统一应用折叠状态
        self.setCurrentItem(current)  # 恢复用户之前选中的会话
        self.verticalScrollBar().setValue(scroll)  # 把滚动条放回刷新前的位置
        self.blockSignals(False)  # 列表准备好以后恢复用户操作信号
