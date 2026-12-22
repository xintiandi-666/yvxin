"""主窗口内的账户、授权和应用设置。"""  # 在主窗口里管理当前用户的资料、套餐和设置
import threading  # 把耗时的请求放到后台线程
from pathlib import Path  # 拼接本机的文件和目录路径

from ..i18n import english, tr  # 按当前界面语言显示提示
from PyQt5.QtCore import Qt, QTimer, pyqtSignal  # 使用界面事件、信号和定时器等基础功能
from PyQt5.QtWidgets import (QCheckBox, QFileDialog, QFormLayout, QFrame,  # 准备这个窗口需要的
                             QHBoxLayout, QLabel, QLineEdit, QPushButton,  # 补齐界面要用的 QHBoxLayout 等 Qt 组件
                             QScrollArea, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)  # 补齐界面要用的 QScrollArea 等 Qt 组件
from .. import keystore, settings  # 从  取出这里需要的接口
from ..api import ApiError  # 使用客户端的请求和错误处理接口
from ..providers import PROVIDER_LABELS  # 从 providers 取出这里需要的接口
from .workspace import icon  # 复用项目目录和会话菜单组件
from .language import language_buttons  # 让设置页和主界面共用切换语言的方法


def masked_card_tail(info):  # 只展示格式正确的卡密后四位
    tail = info.get('code_tail')  # 只取服务端返回的卡密尾号
    if (info.get('status') in ('active', 'expired', 'banned') and isinstance(tail, str)  # 只有符合展示条件的授权才显示卡密尾号
            and len(tail) == 4 and tail.isascii() and tail.isalnum()):  # 还要确认尾号长度和字符合法
        return '••••-' + tail  # 只留下尾号，其余位置用圆点遮住
    return ''  # 尾号无效时不显示卡密片段


def label(text, style=''):  # 创建可按主题设置样式的文字标签
    field = QLabel()  # 给输入框准备一个文字标签
    field.setTextFormat(Qt.PlainText)  # 给输入框指定文字的解析方式
    field.setText(text)  # 更新输入框上显示的文字
    field.setObjectName(style)  # 给输入框指定样式表使用的控件名
    field.setWordWrap(True)  # 给输入框允许长文字自动换行
    return field  # 返回已经设置好样式的文字控件


def button(text, handler, style=''):  # 统一设置按钮的样式和交互方式
    btn = QPushButton(text)  # 创建按钮
    btn.setObjectName(style)  # 给按钮指定样式表使用的控件名
    btn.setCursor(Qt.PointingHandCursor)  # 给按钮设置鼠标移入时的光标
    btn.clicked.connect(handler)  # 点击时执行创建按钮时传入的操作
    return btn  # 让调用方继续给按钮绑定事件


class SettingsPanel(QWidget):  # 用一个面板管理全部设置
    saved = pyqtSignal()  # 保存成功后通知主窗口应用新配置
    cancelled = pyqtSignal()  # 用户取消时通知外层关闭面板
    license_changed = pyqtSignal(dict)  # 声明授权变更信号，方便窗口之间传递事件
    deleted = pyqtSignal()  # 声明注销信号，方便窗口之间传递事件
    completed = pyqtSignal(str, object, str)  # 声明完成信号，方便窗口之间传递事件

    def __init__(self, parent=None, *, api=None, account=None, license_info=None,  # 用当前登录信息和本机设置初始化面板
                 section='account', theme=None):  # 未指定栏目时先打开账户资料页
        super().__init__(parent)  # 让 Qt 管理面板的归属
        self.settings = settings.load()  # 读出用户上次保存的设置
        self.theme = theme or self.settings.get('theme', 'dark')  # 读取“theme”的当前值
        self.keys = keystore.load_keys()  # 读取本机保存的各家模型密钥
        self.api = api  # 复用当前登录的服务连接
        self.account = account or {}  # 资料暂时没取到时用空字典兜底
        self.busy = False  # 操作结束后允许用户再次提交
        self.pages = {}  # 清空页面列表
        self.nav = {}  # 清空导航
        self.completed.connect(self._finish)  # 收到结果后更新当前窗口时调用 _finish
        self._build_ui()  # 先把各个设置页面建立起来
        self.update_license(license_info or {})  # 用最新的授权信息填入套餐字段
        self.select(section)  # 切到用户从菜单里选中的栏目

    def _page(self, key, title, subtitle):  # 给一个设置栏目准备可滚动的页面
        content = QWidget()  # 把这一页的内容放进独立控件
        content.setObjectName('SettingsContent')  # 让主题样式识别表单内容区
        form = QFormLayout(content)  # 用两列排放字段名和输入控件
        form.setContentsMargins(24, 18, 24, 20)  # 按左、上、右、下的顺序设置表单的留白
        form.setVerticalSpacing(14)  # 拉开表单相邻两行的距离
        form.setHorizontalSpacing(20)  # 给标题和右边的输入项留出间距
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)  # 允许输入区随窗口宽度伸展
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)  # 空间不够时把长行分开显示
        scroll = QScrollArea()  # 给长表单套上滚动区
        scroll.setObjectName('SettingsScroll')  # 应用设置页专用的滚动区样式
        scroll.setWidgetResizable(True)  # 让表单宽度跟随可见区域
        scroll.setWidget(content)  # 装入刚创建的内容容器
        self.pages[key] = scroll  # 按栏目名保存可滚动的页面
        self.stack.addWidget(scroll)  # 把滚动区域放进页面容器
        header = QVBoxLayout()  # 让标题栏里的内容从上到下排列
        header.setSpacing(6)  # 给标题栏设置相邻控件的间距 6
        header.addWidget(label(title, 'SettingsTitle'))  # 把标签放进标题栏
        header.addWidget(label(subtitle, 'SettingsMuted'))  # 把标签放进标题栏
        header.addSpacing(15)  # 给标题栏留出固定空间 15
        form.addRow(header)  # 在表单里加入标题栏这一行
        return form  # 把表单交给对应栏目继续添加字段

    def _build_ui(self):  # 左侧放导航，右侧显示选中的设置页
        layout = QHBoxLayout(self)  # 把布局里的内容横向排开
        layout.setContentsMargins(0, 0, 10, 0)  # 按左、上、右、下的顺序设置布局的留白
        layout.setSpacing(10)  # 给布局设置相邻控件的间距 10
        sidebar = QFrame()  # 给侧栏准备单独的显示区域
        sidebar.setObjectName('SettingsNav')  # 给侧栏指定样式表使用的控件名
        sidebar.setFixedWidth(round(225 * max(1, settings.font_scale(self.settings) ** .5)))  # 给侧栏固定宽度
        left = QVBoxLayout(sidebar)  # 让左栏里的内容从上到下排列
        left.setContentsMargins(10, 12, 10, 12)  # 按左、上、右、下的顺序设置左栏的留白
        left.setSpacing(4)  # 给左栏设置相邻控件的间距 4
        layout.addWidget(sidebar)  # 把侧栏放进布局
        self.back = button('  ' + tr('返回应用'), self.cancelled.emit, 'SettingsLink')  # 准备“  ”按钮
        self.back.setIcon(icon('back', self.theme))  # 给返回按钮设置图标
        left.addWidget(self.back)  # 把返回按钮放进左栏
        left.addSpacing(12)  # 给左栏留出固定空间 12
        self.search = QLineEdit()  # 创建用来填写搜索框的输入框
        self.search.setObjectName('SettingsSearch')  # 给搜索框指定样式表使用的控件名
        self.search.setPlaceholderText(tr('搜索设置'))  # 给搜索框设置输入前的提示
        self.search.setClearButtonEnabled(True)  # 允许用户一键清空搜索框
        self.search.addAction(icon('search', self.theme, 'muted'), QLineEdit.LeadingPosition)  # 给搜索框添加菜单入口
        left.addWidget(self.search)  # 把搜索框放进左栏
        self.groups = {}  # 清空分组列表
        for heading, rows in [  # 把设置项按用途分组展示
                ('账户', [('account', 'user', '账户', '姓名 用户名 电子邮箱 注册 删除 注销 name username email delete'),  # 账户分组先放个人资料入口
                        ('license', 'card', '卡密与授权', '套餐 兑换 到期 卡密尾号 后四位 redeem expiry code')]),  # 授权入口支持按卡密相关词搜索
                ('应用', [('general', 'settings', '常规', '字号 大小 工作目录 自动批准 间距 语言 中文 英文 language font size folder workspace'),  # 应用分组包含常规偏好
                        ('keys', 'models', '模型与密钥', 'API Key ' + ' '.join(PROVIDER_LABELS.values()))])]:  # 密钥页也能通过模型相关词找到
            group = label(tr(heading), 'SettingsGroup')  # 用当前语言显示这一组设置的标题
            self.groups[group] = []  # 为这组导航保留一份可筛选的选项列表
            left.addWidget(group)  # 把分组放进左栏
            for key, symbol, title, keywords in rows:  # 每个栏目都要有自己的图标、名称和搜索词
                btn = button('  ' + tr(title), lambda _, k=key: self.select(k), 'SettingsLink')  # 准备“  ”按钮
                btn.setIcon(icon(symbol, self.theme))  # 给按钮设置图标
                btn.setCheckable(True)  # 给按钮允许保留选中状态
                left.addWidget(btn)  # 把按钮放进左栏
                self.nav[key] = btn  # 通过栏目名快速找到对应按钮
                self.groups[group].append((btn, (title + ' ' + tr(title) + ' ' + keywords).lower()))  # 把导航按钮和中英文搜索词登记到当前分组
        self.no_matches = label(tr('没有匹配的设置'), 'SettingsMuted')  # 准备显示“没有匹配的设置”的标签
        self.no_matches.hide()  # 收起无匹配提示
        left.addWidget(self.no_matches)  # 把无匹配提示放进左栏
        self.search.textChanged.connect(self._filter)  # 修改搜索框时调用 _filter
        left.addStretch()  # 让弹性空白占用左栏里剩余的位置
        body = QFrame()  # 给正文区域准备单独的显示区域
        body.setObjectName('SettingsBody')  # 给正文区域指定样式表使用的控件名
        layout.addWidget(body, 1)  # 把正文区域放进布局
        right = QVBoxLayout(body)  # 让右栏里的内容从上到下排列
        right.setContentsMargins(2, 12, 2, 12)  # 按左、上、右、下的顺序设置右栏的留白
        self.stack = QStackedWidget()  # 设置页一次只显示其中一项内容
        right.addWidget(self.stack)  # 把页面容器放进右栏
        self._build_account()  # 填入账号信息、兑换和注销选项
        self.footer = QWidget()  # 用一个容器装下底部操作栏
        right.addWidget(self.footer)  # 把底部操作栏放进右栏
        self._build_preferences()  # 再生成常规偏好和模型设置

    def _filter(self, text):  # 根据搜索文字筛选设置项
        query = text.strip().lower()  # 去掉多余空格，英文搜索不区分大小写
        for group, items in self.groups.items():  # 依次筛选每一组设置
            for btn, keywords in items:  # 检查按钮关联的关键词是否匹配搜索内容
                btn.setVisible(query in keywords)  # 按当前状态决定是否显示按钮
            group.setVisible(any(not btn.isHidden() for btn, _ in items))  # 按当前状态决定是否显示分组
        self.no_matches.setVisible(all(btn.isHidden() for btn in self.nav.values()))  # 按当前状态决定是否显示无匹配提示

    def select(self, section):  # 切到选中的栏目并更新选中状态
        if self.busy:  # 账号请求还没结束时暂时留在当前页面
            return  # 请求还没结束时不切换栏目
        if section == 'verify' and getattr(self, 'section', None) != 'warning':  # 进入注销验证页前要先完成警告页的确认
            return  # 没经过风险提示不能直接跳到注销验证页
        self.section = section  # 记下当前正在查看的栏目
        self.stack.setCurrentWidget(self.pages[section])  # 给页面容器切到指定页面
        self.pages[section].verticalScrollBar().setValue(0)  # 每次进入新栏目时先回到页面顶部
        self.footer.setVisible(section in ('general', 'keys'))  # 按当前状态决定是否显示底部操作栏
        for key, btn in self.nav.items():  # 只把当前栏目对应的按钮设为选中
            btn.setChecked(key == (section if section in self.nav else 'account'))  # 给按钮更新选中状态
        self.code.clear()  # 清空验证码
        self.confirmation.clear()  # 清空确认文字
        self.delete_status.clear()  # 清空注销提示
        self.card.clear()  # 离开页面时清空输入的卡密
        self.redeem_status.clear()  # 清空兑换提示

    def _row(self, form, title, subtitle, value, action=None):  # 把字段名、说明和对应控件排在同一行
        line = QFrame()  # 给这一行准备单独的显示区域
        line.setObjectName('MenuDivider')  # 给这一行指定样式表使用的控件名
        line.setFixedHeight(1)  # 给这一行固定高度 1
        form.addRow(line)  # 在表单里加入这一行这一行
        row = QHBoxLayout()  # 把当前行里的内容横向排开
        row.setSpacing(18)  # 给当前行设置相邻控件的间距 18
        detail = QVBoxLayout()  # 让说明文字里的内容从上到下排列
        detail.setSpacing(5)  # 给说明文字设置相邻控件的间距 5
        detail.addWidget(label(title, 'SettingsHeading'))  # 把标签放进说明文字
        detail.addWidget(label(subtitle, 'SettingsMuted'))  # 把标签放进说明文字
        row.addLayout(detail, 1)  # 把说明文字这一组放进当前行
        if isinstance(value, str):  # 纯文本需要先放进标签再加入布局
            value = label(value, 'SettingsValue')  # 把这项设置的值放到右侧标签里
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)  # 给值调整对齐方式
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)  # 给值设置文字选择和复制方式
            row.addWidget(value, 1)  # 把值放进当前行
        else:  # 不需要拉伸时按控件原本的宽度显示
            row.addWidget(value)  # 把值放进当前行
        if action:  # 带操作入口的行还要在右侧放一个按钮
            row.addWidget(action)  # 把待执行操作放进当前行
        form.addRow(row)  # 在表单里加入当前行这一行
        return value  # 返回右侧的值控件，方便数据变化时更新

    def _build_account(self):  # 准备账号资料、卡密和注销入口
        email = self.account.get('email') or tr('未登录')  # 读取“email”的当前值
        form = self._page('account', tr('账户'), tr('查看你的账户详情'))  # 准备“account”设置页
        form.addRow(label(tr('详细信息'), 'SettingsHeading'))  # 在表单里加入“详细信息”这一行
        self._row(form, tr('姓名'), tr('注册时填写的名字'), self.account.get('username') or tr('未设置'))  # 把“姓名”放进对应的设置行
        self._row(form, tr('电子邮箱'), tr('用于登录和接收验证码'), email)  # 把“电子邮箱”放进对应的设置行
        manage = button(tr('管理卡密'), lambda: self.select('license'))  # 准备“管理卡密”按钮
        self.plan = self._row(form, tr('卡密套餐'), tr('当前账户的授权状态'), '', manage)  # 在账号页留出显示套餐的地方
        self.card_tail = self._row(form, tr('卡密尾号'), tr('最近兑换的卡密后四位'), '')  # 把遮住前面字符的卡密尾号放在套餐下方
        self.expiry = self._row(form, tr('到期时间'), tr('卡密有效期'), '')  # 单独保留到期日期，方便后台加时后更新
        heading = label(tr('账户管理'), 'SettingsHeading')  # 准备显示“账户管理”的标签
        heading.setContentsMargins(0, 24, 0, 0)  # 按左、上、右、下的顺序设置栏目标题的留白
        form.addRow(heading)  # 在表单里加入栏目标题这一行
        self.remove = button(tr('删除'), lambda: self.select('warning'), 'RemoveAccount')  # 准备“删除”按钮
        self._row(form, tr('删除账户'), tr('永久删除账户及其服务端数据'), self.remove)  # 把“删除账户”放进对应的设置行

        form = self._page('license', tr('卡密与授权'), tr('兑换后，卡密将绑定到当前账户。'))  # 准备“license”设置页
        self._row(form, tr('绑定账户'), tr('请核对电子邮箱'), email)  # 把“绑定账户”放进对应的设置行
        self.license_plan = self._row(form, tr('卡密套餐'), tr('当前授权状态'), '')  # 授权页面也要展示当前套餐
        self.license_tail = self._row(form, tr('卡密尾号'), tr('最近兑换的卡密后四位'), '')  # 从授权页同样能核对当前卡密
        self.license_expiry = self._row(form, tr('到期时间'), tr('卡密有效期'), '')  # 两个页面分别保留到期时间控件
        self.card = QLineEdit()  # 给用户留一个粘贴卡密的输入框
        self.card.setPlaceholderText(tr('输入卡密'))  # 空白时提示用户输入卡密
        self.redeem = button(tr('兑换卡密'), self._redeem, 'Primary')  # 准备“兑换卡密”按钮
        self.redeem.setEnabled(False)  # 控制卡密兑换是否可以操作
        self.card.textChanged.connect(lambda text: self.redeem.setEnabled(bool(text.strip())))  # 输入内容只有空格时也不能点兑换
        self.card.returnPressed.connect(self.redeem.click)  # 在卡密框按回车就能兑换
        row = QHBoxLayout()  # 把当前行里的内容横向排开
        row.setSpacing(10)  # 给当前行设置相邻控件的间距 10
        row.addWidget(self.card, 1)  # 让卡密输入框占满兑换按钮以外的空间
        row.addWidget(self.redeem)  # 把卡密兑换放进当前行
        form.addRow(row)  # 在表单里加入当前行这一行
        self.redeem_status = label('', 'SettingsMuted')  # 给兑换结果留一行提示文字
        form.addRow(self.redeem_status)  # 在表单里加入兑换提示这一行

        form = self._page('warning', tr('确认删除账户'), tr('删除后无法恢复，请先核对账户和剩余权益。'))  # 准备“warning”设置页
        self._row(form, tr('即将注销的账户'), tr('电子邮箱'), email)  # 把“即将注销的账户”放进对应的设置行
        form.addRow(label(tr('注销后，所有设备都会退出登录。账户资料、服务端使用记录和卡密授权将被删除，剩余天数作废，已兑换的卡密不能再次使用。')))  # 在表单里加入标签这一行
        form.addRow(label(tr('本机的项目文件、聊天记录、个人密钥和设置会保留。'), 'SettingsMuted'))  # 注销前说明哪些本地文件和设置会保留
        self.proceed = button(tr('我已了解，继续'), lambda: self.select('verify'), 'RemoveAccount')  # 准备“我已了解，继续”按钮
        self._delete_buttons(form, self.proceed)  # 在警告页放入取消和继续操作的按钮

        form = self._page('verify', tr('验证并永久删除'), tr('请使用注册邮箱接收验证码。'))  # 准备“verify”设置页
        self._row(form, tr('验证码收件人'), tr('当前账户的电子邮箱'), email)  # 把“验证码收件人”放进对应的设置行
        row = QHBoxLayout()  # 把当前行里的内容横向排开
        row.setSpacing(10)  # 给当前行设置相邻控件的间距 10
        self.code = QLineEdit()  # 创建用来填写验证码的输入框
        self.code.setMaxLength(6)  # 给验证码限制可输入的字符数 6
        self.code.setPlaceholderText(tr('6 位邮箱验证码'))  # 给验证码设置输入前的提示
        self.send_code = button(tr('发送验证码'), self._send_code)  # 准备“发送验证码”按钮
        self.cooldown = QTimer(self)  # 用计时器控制倒计时
        self.cooldown.setInterval(1000)  # 给倒计时设置触发间隔 1000
        self.cooldown.timeout.connect(self._tick)  # 每次计时器触发就更新重发倒计时
        row.addWidget(self.code, 1)  # 把验证码放进当前行
        row.addWidget(self.send_code)  # 把发码按钮放进当前行
        form.addRow(row)  # 在表单里加入当前行这一行
        form.addRow(label(tr('请手动输入「注销」，确认放弃剩余卡密权益并永久删除此账户。')))  # 在表单里加入标签这一行
        self.confirmation = QLineEdit()  # 创建用来填写确认文字的输入框
        self.confirmation.setPlaceholderText(tr('注销'))  # 给确认文字设置输入前的提示
        form.addRow(self.confirmation)  # 在表单里加入确认文字这一行
        self.delete_status = label('', 'SettingsMuted')  # 给注销流程单独留出错误提示位置
        form.addRow(self.delete_status)  # 在表单里加入注销提示这一行
        self.final_delete = button(tr('确认永久删除'), self._delete, 'RemoveAccount')  # 准备“确认永久删除”按钮
        self.final_delete.setEnabled(False)  # 控制最终注销按钮是否可以操作
        self._delete_buttons(form, self.final_delete)  # 验证页要等信息填齐后才允许最终注销
        for edit in (self.code, self.confirmation):  # 修改验证码或确认文字后重新检查能否提交
            edit.textChanged.connect(self._validate)  # 修改编辑框时调用 _validate

    def _delete_buttons(self, form, action):  # 按注销进度决定哪些按钮可以使用
        buttons = QHBoxLayout()  # 把按钮组里的内容横向排开
        buttons.setSpacing(12)  # 给按钮组设置相邻控件的间距 12
        buttons.addStretch()  # 让弹性空白占用按钮组里剩余的位置
        buttons.addWidget(button(tr('取消'), lambda: self.select('account')))  # 把按钮放进按钮组
        buttons.addWidget(action)  # 把待执行操作放进按钮组
        form.addRow(buttons)  # 在表单里加入按钮组这一行

    def update_license(self, info):  # 同步套餐、卡密尾号和到期时间
        plan = {'day': tr('日卡'), 'month': tr('月卡'), 'year': tr('年卡')}.get(info.get('plan'), tr('卡密'))  # 把后台的套餐代号换成用户能看懂的名称
        status = info.get('status')  # 读取“status”的当前值
        state = {'expired': tr('已过期'), 'banned': tr('已停用'),  # 授权失效时用对应的状态文字
                 'active': tr(f"剩余 {info.get('days_left', 0)} 天")}.get(status)  # 授权正常时改为展示还剩多少天
        for field in (self.plan, self.license_plan):  # 账号页和授权页使用相同的套餐信息
            field.setText(f'{plan} · {state}' if state else tr('未绑定卡密'))  # 有套餐时显示名称和状态，没有时提示未绑定
        tail = masked_card_tail(info)  # 检查尾号格式后再显示
        for field in (self.card_tail, self.license_tail):  # 两个入口一起刷新卡密尾号
            field.setText(tail or '—')  # 让输入框显示“—”
        for field in (self.expiry, self.license_expiry):  # 同时更新两处显示的到期时间
            field.setText(str(info.get('expires_at') or '—'))  # 两处到期时间保持一致，缺少日期就显示横线

    def _validate(self):  # 检查当前输入是否满足操作条件
        code = self.code.text()  # 从输入框读取本次收到的验证码
        self.final_delete.setEnabled(len(code) == 6 and code.isascii() and code.isdigit()  # 控制最终注销按钮是否可以操作
                                     and self.confirmation.text() == tr('注销'))  # 检查手动填写的确认文字是否与界面语言一致

    def _redeem(self):  # 用输入的卡密申请兑换
        if self.card.text().strip():  # 去掉两端空白后还有内容才提交卡密
            self._request('redeem', self.api.redeem_card, self.card.text().strip())  # 把填好的卡密交给后台线程兑换

    def _send_code(self):  # 把注销验证码发到当前账号的注册邮箱
        self._request('send', self.api.send_delete_code)  # 向当前登录用户的邮箱申请验证码

    def _tick(self):  # 每秒更新一次重新发信的倒计时
        self.seconds -= 1  # 倒计时每次减少一秒
        if self.seconds <= 0:  # 等待时间结束后允许再次发信
            self.cooldown.stop()  # 停止倒计时
            self.send_code.setEnabled(True)  # 控制发码按钮是否可以操作
            self.send_code.setText(tr('重新发送'))  # 让发码按钮显示“重新发送”
        else:  # 倒计时还没结束，继续显示剩余秒数
            self.send_code.setText(f'Resend in {self.seconds}s' if english() else f'{self.seconds} 秒后重发')  # 按当前语言显示距离再次发码还要等几秒

    def _delete(self):  # 将验证码和手动确认内容交给服务端
        if self.section == 'verify' and self.final_delete.isEnabled():  # 确认仍在验证页并且允许提交
            self._request('delete', self.api.delete_account, self.code.text(), self.confirmation.text())  # 把验证码和确认语一起提交给注销接口

    def _request(self, action, call, *args):  # 在后台处理账号操作，避免窗口卡住
        if self.busy:  # 上一次请求没结束时忽略重复点击
            return  # 上一次请求还没结束，忽略重复点击
        self.busy = True  # 请求进行中，先挡住重复点击
        self.setEnabled(False)  # 控制当前窗口是否可以操作
        status = self.redeem_status if action == 'redeem' else self.delete_status  # 把当前操作的进度放到对应的提示区
        status.setText(tr('正在处理，请稍候…'))  # 让状态显示“正在处理，请稍候…”

        def run():  # 在工作线程里调用接口并报告结果
            try:  # 在后台请求接口，失败时把原因送回界面
                data = call(*args)  # 在后台调用指定的账号接口
            except ApiError as exc:  # 遇到 ApiError 时在这里处理
                self.completed.emit(action, None, exc.message)  # 通知监听完成信号的窗口更新状态
            except Exception:  # 遇到 Exception 时在这里处理
                self.completed.emit(action, None, '未能确认操作结果，请检查网络和账户状态。')  # 通知监听完成信号的窗口更新状态
            else:  # 请求成功后把返回数据交给界面处理
                self.completed.emit(action, data, '')  # 通知监听完成信号的窗口更新状态

        threading.Thread(target=run, daemon=True).start()  # 让网络请求在后台运行，保持设置窗口可以响应

    def _finish(self, action, data, error):  # 回到界面线程处理兑换、发信或注销结果
        self.busy = False  # 操作结束后允许用户再次提交
        self.setEnabled(True)  # 控制当前窗口是否可以操作
        status = self.redeem_status if action == 'redeem' else self.delete_status  # 把操作结果写回发起请求的那个页面
        if error or not isinstance(data, dict):  # 接口报错或结果格式不对时保留输入，提示重试
            status.setText(tr(error or '服务器返回异常，请稍后重试。'))  # 让状态显示“服务器返回异常，请稍后重试。”
            return  # 请求失败时保留当前页面供用户重试
        if action == 'send':  # 发信成功后开始倒计时
            self.seconds = 61  # 第一次立即刷新后，界面从六十秒开始倒计时
            self.send_code.setEnabled(False)  # 控制发码按钮是否可以操作
            self._tick()  # 发信成功就立即更新重发按钮
            self.cooldown.start()  # 启动倒计时
            self.code.setFocus()  # 把输入焦点移到验证码
            status.setText(tr(data.get('message') or '验证码已发送'))  # 显示服务端返回的发码结果
        elif action == 'redeem' and isinstance(data.get('license'), dict):  # 兑换成功后用服务端结果刷新当前授权
            self.card.clear()  # 兑换成功后清空刚输入的卡密
            self.update_license(data['license'])  # 用兑换结果刷新套餐、尾号和到期时间
            self.license_changed.emit(data['license'])  # 通知监听授权变更信号的窗口更新状态
            status.setText(tr(data.get('message') or '兑换成功'))  # 兑换后显示服务器的提示，没给提示就显示兑换成功
        elif action == 'delete' and data.get('deleted') is True:  # 只有服务端明确返回已删除才结束登录
            self.deleted.emit()  # 通知监听注销信号的窗口更新状态
        else:  # 返回结果不明确时提醒用户核实账号状态
            status.setText(tr('未能确认操作结果，请核对账户状态。'))  # 让状态显示“未能确认操作结果，请核对账户状态。”

    def _percent(self, minimum, maximum, value):  # 创建显示百分数的缩放输入框
        spin = QSpinBox()  # 使用只接受整数的数值框
        spin.setButtonSymbols(QSpinBox.NoButtons)  # 隐藏右侧的小箭头
        spin.setAlignment(Qt.AlignCenter)  # 把百分数显示在输入框中间
        spin.setRange(minimum, maximum)  # 各项采用自己的缩放上下限
        spin.setSingleStep(5)  # 每次调整五个百分点
        spin.setSuffix(' %')  # 在数字后标出百分号
        spin.setValue(round(value * 100))  # 把保存的倍率转换成百分数
        return spin  # 交给对应的滑动条配合使用

    def _build_preferences(self):  # 准备语言、外观和模型等本机选项
        layout = QVBoxLayout(self.footer)  # 让布局里的内容从上到下排列
        layout.setContentsMargins(24, 0, 24, 6)  # 按左、上、右、下的顺序设置布局的留白
        form = self._page('general', tr('常规'), tr('调整文字大小、控件间距和工作目录。'))  # 准备“general”设置页
        choice = QHBoxLayout()  # 把选项里的内容横向排开
        self.language = language_buttons(self, choice, None)  # 让用户在两种界面语言间选择
        choice.addStretch()  # 让弹性空白占用选项里剩余的位置
        form.addRow(tr('语言'), choice)  # 在表单里加入“语言”这一行
        self.font_spin = self._percent(80, 150, settings.font_scale(self.settings))  # 界面字号可调整到 80% 至 150%
        self.chat_spin = self._percent(80, 160, settings.chat_scale(self.settings))  # 聊天文字允许单独放大到 160%
        self.ui_spin = self._percent(85, 125, settings.ui_scale(self.settings))  # 控件与间距的范围更窄
        for label, spin in [(tr('界面字号'), self.font_spin), (tr('聊天字号'), self.chat_spin),  # 分别设置界面字号和聊天字号
                            (tr('控件与间距'), self.ui_spin)]:  # 控件和间距的缩放与聊天文字分开调节
            # 滑块用于快速比较，数字框保留精确输入和键盘操作。
            slider = QSlider(Qt.Horizontal)  # 创建可以左右拖动的滑块
            slider.setAccessibleName(label)  # 让读屏软件知道拖动会调整什么
            spin.setAccessibleName(label + '百分比')  # 给数字框加上百分比提示
            slider.setRange(spin.minimum(), spin.maximum())  # 滑动范围与数字框保持一致
            slider.setValue(spin.value())  # 滑块移到当前配置的位置
            slider.valueChanged.connect(spin.setValue)  # 拖动时同步右侧数值
            spin.valueChanged.connect(slider.setValue)  # 手动输入数字时也要移动滑块
            scale_row = QHBoxLayout()  # 让滑块和数值框排在同一行
            scale_row.setSpacing(14)  # 避免两者紧贴
            scale_row.addWidget(slider, 1)  # 剩余宽度优先留给滑块
            scale_row.addWidget(spin)  # 右边显示具体百分比
            form.addRow(label, scale_row)  # 把这一组缩放选项加入表单
        self.preview = QLabel()  # 准备两行文字做效果预览
        self.preview.setObjectName('SettingsPreview')  # 应用预览区专用底色
        self.preview.setWordWrap(True)  # 面板较窄时允许预览换行
        form.addRow(self.preview)  # 让预览区跨过表单两列
        for spin in (self.font_spin, self.chat_spin, self.ui_spin):  # 监听三种尺寸设置
            spin.valueChanged.connect(self._preview)  # 任意一项变化都立即更新预览
        reset = QPushButton(tr('恢复默认大小'))  # 创建“恢复默认大小”按钮
        reset.clicked.connect(self._reset_sizes)  # 点击后让三项回到原始倍率
        reset_row = QHBoxLayout()  # 单独用一行放重置按钮
        reset_row.addStretch()  # 把前面的空白撑开
        reset_row.addWidget(reset)  # 重置按钮靠右显示
        form.addRow(reset_row)  # 放到预览区下方
        row = QHBoxLayout()  # 给目录输入框和浏览按钮准备一行
        self.dir_input = QLineEdit(self.settings.get('working_dir', str(Path.home())))  # 默认显示现有目录，没设时用用户主目录
        row.setSpacing(10)  # 给当前行设置相邻控件的间距 10
        browse = QPushButton(tr('选择…'))  # 创建“选择…”按钮
        browse.clicked.connect(self._pick_dir)  # 打开系统目录选择器
        row.addWidget(self.dir_input, 1)  # 目录较长，输入框占满剩余空间
        row.addWidget(browse)  # 选择按钮紧挨输入框
        form.addRow(tr('工作目录'), row)  # 在表单里加入“工作目录”这一行
        self.auto_approve = QCheckBox(tr('自动批准文件写入与修改'))  # 写文件前是否自动批准由这个选项控制
        self.auto_approve.setChecked(bool(self.settings.get('auto_approve_writes')))  # 按当前设置恢复勾选状态
        form.addRow('', self.auto_approve)  # 复选框自带文字，无需额外行名
        hint = QLabel(tr('文件工具限于工作目录。执行命令需逐次确认，命令可以访问目录外的文件和网络。'))  # 给提示准备一个文字标签
        hint.setWordWrap(True)  # 较长的权限提示自动折行
        hint.setObjectName('OverlayBody')  # 使用较轻的说明文字样式
        form.addRow(hint)  # 把提示放在权限设置下方
        key_form = self._page('keys', tr('模型与密钥'), tr('设置在这台设备上使用的个人 API Key。'))  # 准备“keys”设置页
        self.key_inputs = {}  # 保存服务商和对应输入框的关系
        for provider, label in PROVIDER_LABELS.items():  # 为每家服务商创建一个输入项
            edit = QLineEdit(self.keys.get(provider, ''))  # 已有密钥时回填，没有就留空
            edit.setEchoMode(QLineEdit.Password)  # 用掩码遮住密钥内容
            edit.setPlaceholderText(tr('输入 API Key'))  # 给编辑框设置输入前的提示
            key_form.addRow(tr(label), edit)  # 在表单里加入tr这一行
            self.key_inputs[provider] = edit  # 按模型厂商记住输入框，保存时逐个读取
        note = QLabel('Windows DPAPI protects keys on this device. Your pass covers enabled providers. Other models need a personal key.'  # 给note准备一个文字标签
                      if english() else '密钥经 Windows DPAPI 加密保存在本机。有效卡密优先使用已开通的厂商线路，其他模型需个人密钥。')  # 提示个人密钥在本机加密保存
        note.setWordWrap(True)  # 允许说明随页面宽度折行
        note.setObjectName('OverlayBody')  # 让说明文字和前一页一致
        key_form.addRow(note)  # 放在全部密钥输入框之后
        self.error_label = QLabel()  # 预留验证或保存失败的提示位置
        self.error_label.setWordWrap(True)  # 长错误消息可以分行显示
        self.error_label.setStyleSheet('color:#c2413b;')  # 用红色标出错误
        self.error_label.hide()  # 没有错误时不占用位置
        layout.addWidget(self.error_label)  # 把错误提示放在底部按钮上方
        buttons = QHBoxLayout()  # 横排取消和保存两个按钮
        buttons.addStretch(1)  # 将按钮推到右侧
        cancel = QPushButton(tr('取消'))  # 创建“取消”按钮
        cancel.clicked.connect(self.cancelled.emit)  # 点击取消按钮时调用 emit
        save = QPushButton(tr('保存设置'))  # 创建“保存设置”按钮
        save.setObjectName('Primary')  # 用主题重点色突出保存操作
        save.clicked.connect(self._save)  # 保存前先检查表单
        buttons.addWidget(cancel)  # 左侧放取消按钮
        buttons.addWidget(save)  # 右侧放保存按钮
        layout.addLayout(buttons)  # 把操作区放在滚动区外
        self._preview()  # 按当前三个倍率显示初始预览

    def _preview(self):  # 即时显示本轮调整的大小
        """只预览尺寸，不在取消操作时写入配置或密钥。"""  # 预览只改界面，用户可以随时取消
        self.preview.setText(  # 用两种文字对比缩放效果
            f'<span style="font-size:{round(13 * self.font_spin.value() / 100)}px">{tr("界面文字预览")}</span><br>'  # 根据界面字号预览设置页里的文字
            f'<span style="font-size:{round(16 * self.chat_spin.value() / 100)}px">{tr("这是一段聊天内容。")}</span>')  # 按聊天字号另画一行消息示例
        self.preview.setMargin(round(12 * self.ui_spin.value() / 100))  # 用文字四周的留白演示间距缩放

    def _reset_sizes(self):  # 将三种大小恢复到默认值
        for spin in (self.font_spin, self.chat_spin, self.ui_spin):  # 依次取出字号和控件的百分比输入框
            spin.setValue(100)  # 全部设为原始大小，同时触发预览刷新

    def _pick_dir(self):  # 让用户从文件夹对话框选择工作位置
        path = QFileDialog.getExistingDirectory(self, tr('选择工作目录'), self.dir_input.text())  # 让用户在本机选择要使用的文件夹
        if path:  # 用户确实选了文件夹时
            self.dir_input.setText(path)  # 更新表单中的目录，暂不保存

    def _save(self):  # 检查目录并保存全部设置
        work = self.dir_input.text().strip()  # 去掉路径前后多余的空白
        if work != self.settings.get('working_dir') and work and not Path(work).is_dir():  # 工作目录发生变化时才更新原来的设置
            self.select('general')  # 目录设置有变化时回到常规页展示
            self.error_label.setText(tr('工作目录不存在，请重新选择'))  # 让错误提示标签显示“工作目录不存在，请重新选择”
            self.error_label.show()  # 显示刚才隐藏的错误提示
            return  # 先留在面板中等用户修正
        self.settings.update(language="en" if self.language.checkedId() == 1 else "zh-CN",  # 给设置刷新
                             font_scale=self.font_spin.value() / 100,  # 把界面字号百分数还原为倍率
                             chat_scale=self.chat_spin.value() / 100,  # 分开保存聊天文字倍率
                             ui_scale=self.ui_spin.value() / 100,  # 保存控件和间距的倍率
                             working_dir=work or str(Path.home()),  # 目录留空时使用用户主目录
                             auto_approve_writes=self.auto_approve.isChecked())  # 记录用户是否同意自动修改文件
        try:  # 准备写入两类本机配置
            keystore.save_keys({p: e.text().strip() for p, e in self.key_inputs.items()})  # 按服务商收集密钥并去掉首尾空格
            settings.save(self.settings)  # 再保存主题、路径和权限等设置
        except OSError as exc:  # 文件读写出错时
            self.error_label.setText(f'Save failed: {exc}' if english() else f'保存失败：{exc}')  # 更新错误提示标签上显示的文字
            self.error_label.show()  # 让用户看见错误消息
            return  # 本次不发送保存成功通知
        self.saved.emit()  # 让主窗口应用刚保存的设置
