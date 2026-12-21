"""主窗口内的账户、授权和应用设置。"""
import threading
from pathlib import Path

from ..i18n import english, tr
from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (QCheckBox, QFileDialog, QFormLayout, QFrame,
                             QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QScrollArea, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)
from .. import keystore, settings
from ..api import ApiError
from ..providers import PROVIDER_LABELS
from .workspace import icon
from .language import language_buttons


def masked_card_tail(info):
    tail = info.get('code_tail')
    if (info.get('status') in ('active', 'expired', 'banned') and isinstance(tail, str)
            and len(tail) == 4 and tail.isascii() and tail.isalnum()):
        return '••••-' + tail
    return ''


def label(text, style=''):
    field = QLabel()
    field.setTextFormat(Qt.PlainText)
    field.setText(text)
    field.setObjectName(style)
    field.setWordWrap(True)
    return field


def button(text, handler, style=''):
    btn = QPushButton(text)
    btn.setObjectName(style)
    btn.setCursor(Qt.PointingHandCursor)
    btn.clicked.connect(handler)
    return btn


class SettingsPanel(QWidget):  # 用一个面板管理全部设置
    saved = pyqtSignal()  # 保存成功后通知主窗口应用新配置
    cancelled = pyqtSignal()  # 用户取消时通知外层关闭面板
    license_changed = pyqtSignal(dict)
    deleted = pyqtSignal()
    completed = pyqtSignal(str, object, str)

    def __init__(self, parent=None, *, api=None, account=None, license_info=None,
                 section='account', theme=None):
        super().__init__(parent)  # 让 Qt 管理面板的归属
        self.settings = settings.load()  # 读出用户上次保存的设置
        self.theme = theme or self.settings.get('theme', 'dark')
        self.keys = keystore.load_keys()
        self.api = api
        self.account = account or {}
        self.busy = False
        self.pages = {}
        self.nav = {}
        self.completed.connect(self._finish)
        self._build_ui()
        self.update_license(license_info or {})
        self.select(section)

    def _page(self, key, title, subtitle):
        content = QWidget()  # 把这一页的内容放进独立控件
        content.setObjectName('SettingsContent')  # 让主题样式识别表单内容区
        form = QFormLayout(content)  # 用两列排放字段名和输入控件
        form.setContentsMargins(24, 18, 24, 20)
        form.setVerticalSpacing(14)
        form.setHorizontalSpacing(20)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)  # 允许输入区随窗口宽度伸展
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)  # 空间不够时把长行分开显示
        scroll = QScrollArea()  # 给长表单套上滚动区
        scroll.setObjectName('SettingsScroll')  # 应用设置页专用的滚动区样式
        scroll.setWidgetResizable(True)  # 让表单宽度跟随可见区域
        scroll.setWidget(content)  # 装入刚创建的内容容器
        self.pages[key] = scroll
        self.stack.addWidget(scroll)
        header = QVBoxLayout()
        header.setSpacing(6)
        header.addWidget(label(title, 'SettingsTitle'))
        header.addWidget(label(subtitle, 'SettingsMuted'))
        header.addSpacing(15)
        form.addRow(header)
        return form

    def _build_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 10, 0)
        layout.setSpacing(10)
        sidebar = QFrame()
        sidebar.setObjectName('SettingsNav')
        sidebar.setFixedWidth(round(225 * max(1, settings.font_scale(self.settings) ** .5)))
        left = QVBoxLayout(sidebar)
        left.setContentsMargins(10, 12, 10, 12)
        left.setSpacing(4)
        layout.addWidget(sidebar)
        self.back = button('  ' + tr('返回应用'), self.cancelled.emit, 'SettingsLink')
        self.back.setIcon(icon('back', self.theme))
        left.addWidget(self.back)
        left.addSpacing(12)
        self.search = QLineEdit()
        self.search.setObjectName('SettingsSearch')
        self.search.setPlaceholderText(tr('搜索设置'))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon('search', self.theme, 'muted'), QLineEdit.LeadingPosition)
        left.addWidget(self.search)
        self.groups = {}
        for heading, rows in [
                ('账户', [('account', 'user', '账户', '姓名 用户名 电子邮箱 注册 删除 注销 name username email delete'),
                        ('license', 'card', '卡密与授权', '套餐 兑换 到期 卡密尾号 后四位 redeem expiry code')]),
                ('应用', [('general', 'settings', '常规', '字号 大小 工作目录 自动批准 间距 语言 中文 英文 language font size folder workspace'),
                        ('keys', 'models', '模型与密钥', 'API Key ' + ' '.join(PROVIDER_LABELS.values()))])]:
            group = label(tr(heading), 'SettingsGroup')
            self.groups[group] = []
            left.addWidget(group)
            for key, symbol, title, keywords in rows:
                btn = button('  ' + tr(title), lambda _, k=key: self.select(k), 'SettingsLink')
                btn.setIcon(icon(symbol, self.theme))
                btn.setCheckable(True)
                left.addWidget(btn)
                self.nav[key] = btn
                self.groups[group].append((btn, (title + ' ' + tr(title) + ' ' + keywords).lower()))
        self.no_matches = label(tr('没有匹配的设置'), 'SettingsMuted')
        self.no_matches.hide()
        left.addWidget(self.no_matches)
        self.search.textChanged.connect(self._filter)
        left.addStretch()
        body = QFrame()
        body.setObjectName('SettingsBody')
        layout.addWidget(body, 1)
        right = QVBoxLayout(body)
        right.setContentsMargins(2, 12, 2, 12)
        self.stack = QStackedWidget()
        right.addWidget(self.stack)
        self._build_account()
        self.footer = QWidget()
        right.addWidget(self.footer)
        self._build_preferences()

    def _filter(self, text):
        query = text.strip().lower()
        for group, items in self.groups.items():
            for btn, keywords in items:
                btn.setVisible(query in keywords)
            group.setVisible(any(not btn.isHidden() for btn, _ in items))
        self.no_matches.setVisible(all(btn.isHidden() for btn in self.nav.values()))

    def select(self, section):
        if self.busy:
            return
        if section == 'verify' and getattr(self, 'section', None) != 'warning':
            return
        self.section = section
        self.stack.setCurrentWidget(self.pages[section])
        self.pages[section].verticalScrollBar().setValue(0)
        self.footer.setVisible(section in ('general', 'keys'))
        for key, btn in self.nav.items():
            btn.setChecked(key == (section if section in self.nav else 'account'))
        self.code.clear()
        self.confirmation.clear()
        self.delete_status.clear()
        self.card.clear()
        self.redeem_status.clear()

    def _row(self, form, title, subtitle, value, action=None):
        line = QFrame()
        line.setObjectName('MenuDivider')
        line.setFixedHeight(1)
        form.addRow(line)
        row = QHBoxLayout()
        row.setSpacing(18)
        detail = QVBoxLayout()
        detail.setSpacing(5)
        detail.addWidget(label(title, 'SettingsHeading'))
        detail.addWidget(label(subtitle, 'SettingsMuted'))
        row.addLayout(detail, 1)
        if isinstance(value, str):
            value = label(value, 'SettingsValue')
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            row.addWidget(value, 1)
        else:
            row.addWidget(value)
        if action:
            row.addWidget(action)
        form.addRow(row)
        return value

    def _build_account(self):
        email = self.account.get('email') or tr('未登录')
        form = self._page('account', tr('账户'), tr('查看你的账户详情'))
        form.addRow(label(tr('详细信息'), 'SettingsHeading'))
        self._row(form, tr('姓名'), tr('注册时填写的名字'), self.account.get('username') or tr('未设置'))
        self._row(form, tr('电子邮箱'), tr('用于登录和接收验证码'), email)
        manage = button(tr('管理卡密'), lambda: self.select('license'))
        self.plan = self._row(form, tr('卡密套餐'), tr('当前账户的授权状态'), '', manage)
        self.card_tail = self._row(form, tr('卡密尾号'), tr('最近兑换的卡密后四位'), '')
        self.expiry = self._row(form, tr('到期时间'), tr('卡密有效期'), '')
        heading = label(tr('账户管理'), 'SettingsHeading')
        heading.setContentsMargins(0, 24, 0, 0)
        form.addRow(heading)
        self.remove = button(tr('删除'), lambda: self.select('warning'), 'RemoveAccount')
        self._row(form, tr('删除账户'), tr('永久删除账户及其服务端数据'), self.remove)

        form = self._page('license', tr('卡密与授权'), tr('兑换后，卡密将绑定到当前账户。'))
        self._row(form, tr('绑定账户'), tr('请核对电子邮箱'), email)
        self.license_plan = self._row(form, tr('卡密套餐'), tr('当前授权状态'), '')
        self.license_tail = self._row(form, tr('卡密尾号'), tr('最近兑换的卡密后四位'), '')
        self.license_expiry = self._row(form, tr('到期时间'), tr('卡密有效期'), '')
        self.card = QLineEdit()
        self.card.setPlaceholderText(tr('输入卡密'))
        self.redeem = button(tr('兑换卡密'), self._redeem, 'Primary')
        self.redeem.setEnabled(False)
        self.card.textChanged.connect(lambda text: self.redeem.setEnabled(bool(text.strip())))
        self.card.returnPressed.connect(self.redeem.click)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self.card, 1)
        row.addWidget(self.redeem)
        form.addRow(row)
        self.redeem_status = label('', 'SettingsMuted')
        form.addRow(self.redeem_status)

        form = self._page('warning', tr('确认删除账户'), tr('删除后无法恢复，请先核对账户和剩余权益。'))
        self._row(form, tr('即将注销的账户'), tr('电子邮箱'), email)
        form.addRow(label(tr('注销后，所有设备都会退出登录。账户资料、服务端使用记录和卡密授权将被删除，剩余天数作废，已兑换的卡密不能再次使用。')))
        form.addRow(label(tr('本机的项目文件、聊天记录、个人密钥和设置会保留。'), 'SettingsMuted'))
        self.proceed = button(tr('我已了解，继续'), lambda: self.select('verify'), 'RemoveAccount')
        self._delete_buttons(form, self.proceed)

        form = self._page('verify', tr('验证并永久删除'), tr('请使用注册邮箱接收验证码。'))
        self._row(form, tr('验证码收件人'), tr('当前账户的电子邮箱'), email)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.code = QLineEdit()
        self.code.setMaxLength(6)
        self.code.setPlaceholderText(tr('6 位邮箱验证码'))
        self.send_code = button(tr('发送验证码'), self._send_code)
        self.cooldown = QTimer(self)
        self.cooldown.setInterval(1000)
        self.cooldown.timeout.connect(self._tick)
        row.addWidget(self.code, 1)
        row.addWidget(self.send_code)
        form.addRow(row)
        form.addRow(label(tr('请手动输入「注销」，确认放弃剩余卡密权益并永久删除此账户。')))
        self.confirmation = QLineEdit()
        self.confirmation.setPlaceholderText(tr('注销'))
        form.addRow(self.confirmation)
        self.delete_status = label('', 'SettingsMuted')
        form.addRow(self.delete_status)
        self.final_delete = button(tr('确认永久删除'), self._delete, 'RemoveAccount')
        self.final_delete.setEnabled(False)
        self._delete_buttons(form, self.final_delete)
        for edit in (self.code, self.confirmation):
            edit.textChanged.connect(self._validate)

    def _delete_buttons(self, form, action):
        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        buttons.addStretch()
        buttons.addWidget(button(tr('取消'), lambda: self.select('account')))
        buttons.addWidget(action)
        form.addRow(buttons)

    def update_license(self, info):
        plan = {'day': tr('日卡'), 'month': tr('月卡'), 'year': tr('年卡')}.get(info.get('plan'), tr('卡密'))
        status = info.get('status')
        state = {'expired': tr('已过期'), 'banned': tr('已停用'),
                 'active': tr(f"剩余 {info.get('days_left', 0)} 天")}.get(status)
        for field in (self.plan, self.license_plan):
            field.setText(f'{plan} · {state}' if state else tr('未绑定卡密'))
        tail = masked_card_tail(info)
        for field in (self.card_tail, self.license_tail):
            field.setText(tail or '—')
        for field in (self.expiry, self.license_expiry):
            field.setText(str(info.get('expires_at') or '—'))

    def _validate(self):
        code = self.code.text()
        self.final_delete.setEnabled(len(code) == 6 and code.isascii() and code.isdigit()
                                     and self.confirmation.text() == tr('注销'))

    def _redeem(self):
        if self.card.text().strip():
            self._request('redeem', self.api.redeem_card, self.card.text().strip())

    def _send_code(self):
        self._request('send', self.api.send_delete_code)

    def _tick(self):
        self.seconds -= 1
        if self.seconds <= 0:
            self.cooldown.stop()
            self.send_code.setEnabled(True)
            self.send_code.setText(tr('重新发送'))
        else:
            self.send_code.setText(f'Resend in {self.seconds}s' if english() else f'{self.seconds} 秒后重发')

    def _delete(self):
        if self.section == 'verify' and self.final_delete.isEnabled():
            self._request('delete', self.api.delete_account, self.code.text(), self.confirmation.text())

    def _request(self, action, call, *args):
        if self.busy:
            return
        self.busy = True
        self.setEnabled(False)
        status = self.redeem_status if action == 'redeem' else self.delete_status
        status.setText(tr('正在处理，请稍候…'))

        def run():
            try:
                data = call(*args)
            except ApiError as exc:
                self.completed.emit(action, None, exc.message)
            except Exception:
                self.completed.emit(action, None, '未能确认操作结果，请检查网络和账户状态。')
            else:
                self.completed.emit(action, data, '')

        threading.Thread(target=run, daemon=True).start()

    def _finish(self, action, data, error):
        self.busy = False
        self.setEnabled(True)
        status = self.redeem_status if action == 'redeem' else self.delete_status
        if error or not isinstance(data, dict):
            status.setText(tr(error or '服务器返回异常，请稍后重试。'))
            return
        if action == 'send':
            self.seconds = 61
            self.send_code.setEnabled(False)
            self._tick()
            self.cooldown.start()
            self.code.setFocus()
            status.setText(tr(data.get('message') or '验证码已发送'))
        elif action == 'redeem' and isinstance(data.get('license'), dict):
            self.card.clear()
            self.update_license(data['license'])
            self.license_changed.emit(data['license'])
            status.setText(tr(data.get('message') or '兑换成功'))
        elif action == 'delete' and data.get('deleted') is True:
            self.deleted.emit()
        else:
            status.setText(tr('未能确认操作结果，请核对账户状态。'))

    def _percent(self, minimum, maximum, value):  # 创建显示百分数的缩放输入框
        spin = QSpinBox()  # 使用只接受整数的数值框
        spin.setButtonSymbols(QSpinBox.NoButtons)  # 隐藏右侧的小箭头
        spin.setAlignment(Qt.AlignCenter)  # 把百分数显示在输入框中间
        spin.setRange(minimum, maximum)  # 各项采用自己的缩放上下限
        spin.setSingleStep(5)  # 每次调整五个百分点
        spin.setSuffix(' %')  # 在数字后标出百分号
        spin.setValue(round(value * 100))  # 把保存的倍率转换成百分数
        return spin  # 交给对应的滑动条配合使用

    def _build_preferences(self):
        layout = QVBoxLayout(self.footer)
        layout.setContentsMargins(24, 0, 24, 6)
        form = self._page('general', tr('常规'), tr('调整文字大小、控件间距和工作目录。'))
        choice = QHBoxLayout()
        self.language = language_buttons(self, choice, None)
        choice.addStretch()
        form.addRow(tr('语言'), choice)
        self.font_spin = self._percent(80, 150, settings.font_scale(self.settings))  # 界面字号可调整到 80% 至 150%
        self.chat_spin = self._percent(80, 160, settings.chat_scale(self.settings))  # 聊天文字允许单独放大到 160%
        self.ui_spin = self._percent(85, 125, settings.ui_scale(self.settings))  # 控件与间距的范围更窄
        for label, spin in [(tr('界面字号'), self.font_spin), (tr('聊天字号'), self.chat_spin),
                            (tr('控件与间距'), self.ui_spin)]:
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
        reset = QPushButton(tr('恢复默认大小'))
        reset.clicked.connect(self._reset_sizes)  # 点击后让三项回到原始倍率
        reset_row = QHBoxLayout()  # 单独用一行放重置按钮
        reset_row.addStretch()  # 把前面的空白撑开
        reset_row.addWidget(reset)  # 重置按钮靠右显示
        form.addRow(reset_row)  # 放到预览区下方
        row = QHBoxLayout()  # 给目录输入框和浏览按钮准备一行
        self.dir_input = QLineEdit(self.settings.get('working_dir', str(Path.home())))  # 默认显示现有目录，没设时用用户主目录
        row.setSpacing(10)
        browse = QPushButton(tr('选择…'))
        browse.clicked.connect(self._pick_dir)  # 打开系统目录选择器
        row.addWidget(self.dir_input, 1)  # 目录较长，输入框占满剩余空间
        row.addWidget(browse)  # 选择按钮紧挨输入框
        form.addRow(tr('工作目录'), row)
        self.auto_approve = QCheckBox(tr('自动批准文件写入与修改'))
        self.auto_approve.setChecked(bool(self.settings.get('auto_approve_writes')))  # 按当前设置恢复勾选状态
        form.addRow('', self.auto_approve)  # 复选框自带文字，无需额外行名
        hint = QLabel(tr('文件工具限于工作目录。执行命令需逐次确认，命令可以访问目录外的文件和网络。'))
        hint.setWordWrap(True)  # 较长的权限提示自动折行
        hint.setObjectName('OverlayBody')  # 使用较轻的说明文字样式
        form.addRow(hint)  # 把提示放在权限设置下方
        key_form = self._page('keys', tr('模型与密钥'), tr('设置在这台设备上使用的个人 API Key。'))
        self.key_inputs = {}  # 保存服务商和对应输入框的关系
        for provider, label in PROVIDER_LABELS.items():  # 为每家服务商创建一个输入项
            edit = QLineEdit(self.keys.get(provider, ''))  # 已有密钥时回填，没有就留空
            edit.setEchoMode(QLineEdit.Password)  # 用掩码遮住密钥内容
            edit.setPlaceholderText(tr('输入 API Key'))
            key_form.addRow(tr(label), edit)
            self.key_inputs[provider] = edit
        note = QLabel('Windows DPAPI protects keys on this device. Your pass covers enabled providers. Other models need a personal key.'
                      if english() else '密钥经 Windows DPAPI 加密保存在本机。有效卡密优先使用已开通的厂商线路，其他模型需个人密钥。')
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
        cancel = QPushButton(tr('取消'))
        cancel.clicked.connect(self.cancelled.emit)
        save = QPushButton(tr('保存设置'))
        save.setObjectName('Primary')  # 用主题重点色突出保存操作
        save.clicked.connect(self._save)  # 保存前先检查表单
        buttons.addWidget(cancel)  # 左侧放取消按钮
        buttons.addWidget(save)  # 右侧放保存按钮
        layout.addLayout(buttons)  # 把操作区放在滚动区外
        self._preview()  # 按当前三个倍率显示初始预览

    def _preview(self):  # 即时显示本轮调整的大小
        """只预览尺寸，不在取消操作时写入配置或密钥。"""  # 预览只改界面，用户可以随时取消
        self.preview.setText(  # 用两种文字对比缩放效果
            f'<span style="font-size:{round(13 * self.font_spin.value() / 100)}px">{tr("界面文字预览")}</span><br>'
            f'<span style="font-size:{round(16 * self.chat_spin.value() / 100)}px">{tr("这是一段聊天内容。")}</span>')
        self.preview.setMargin(round(12 * self.ui_spin.value() / 100))  # 用文字四周的留白演示间距缩放

    def _reset_sizes(self):  # 将三种大小恢复到默认值
        for spin in (self.font_spin, self.chat_spin, self.ui_spin):  # 依次取出字号和控件的百分比输入框
            spin.setValue(100)  # 全部设为原始大小，同时触发预览刷新

    def _pick_dir(self):  # 让用户从文件夹对话框选择工作位置
        path = QFileDialog.getExistingDirectory(self, tr('选择工作目录'), self.dir_input.text())
        if path:  # 用户确实选了文件夹时
            self.dir_input.setText(path)  # 更新表单中的目录，暂不保存

    def _save(self):  # 检查目录并保存全部设置
        work = self.dir_input.text().strip()  # 去掉路径前后多余的空白
        if work != self.settings.get('working_dir') and work and not Path(work).is_dir():
            self.select('general')
            self.error_label.setText(tr('工作目录不存在，请重新选择'))
            self.error_label.show()  # 显示刚才隐藏的错误提示
            return  # 先留在面板中等用户修正
        self.settings.update(language="en" if self.language.checkedId() == 1 else "zh-CN",
                             font_scale=self.font_spin.value() / 100,  # 把界面字号百分数还原为倍率
                             chat_scale=self.chat_spin.value() / 100,  # 分开保存聊天文字倍率
                             ui_scale=self.ui_spin.value() / 100,  # 保存控件和间距的倍率
                             working_dir=work or str(Path.home()),  # 目录留空时使用用户主目录
                             auto_approve_writes=self.auto_approve.isChecked())  # 记录用户是否同意自动修改文件
        try:  # 准备写入两类本机配置
            keystore.save_keys({p: e.text().strip() for p, e in self.key_inputs.items()})  # 按服务商收集密钥并去掉首尾空格
            settings.save(self.settings)  # 再保存主题、路径和权限等设置
        except OSError as exc:  # 文件读写出错时
            self.error_label.setText(f'Save failed: {exc}' if english() else f'保存失败：{exc}')
            self.error_label.show()  # 让用户看见错误消息
            return  # 本次不发送保存成功通知
        self.saved.emit()  # 让主窗口应用刚保存的设置
