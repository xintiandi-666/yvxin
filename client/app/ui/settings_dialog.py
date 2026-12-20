"""分标签设置面板：外观、工作区与模型密钥；保存后统一应用。"""  # 用户可以在这里调整外观、工作目录和密钥
from pathlib import Path  # 用路径对象定位文件
from PyQt5.QtCore import Qt, pyqtSignal  # 使用 Qt 的方向、对齐常量和信号
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout,  # 准备勾选框、下拉框、目录选择和表单布局
                             QHBoxLayout, QLabel, QLineEdit, QPushButton,  # 准备输入框、文字、按钮和横向布局
                             QScrollArea, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget)  # 引入滚动区域、缩放控件和分页容器
from .. import keystore, settings  # 分别读写本机的模型密钥与偏好设置
from ..providers import PROVIDER_LABELS  # 取出各家模型服务商的显示名称


class SettingsPanel(QWidget):  # 用一个面板管理全部设置
    saved = pyqtSignal()  # 保存成功后通知主窗口应用新配置
    cancelled = pyqtSignal()  # 用户取消时通知外层关闭面板

    def __init__(self, parent=None):  # 接收承载设置面板的父控件
        super().__init__(parent)  # 让 Qt 管理面板的归属
        self.settings = settings.load()  # 读出用户上次保存的设置
        self.keys = keystore.load_keys()  # 加载本机保存的服务商密钥
        self._build_ui()  # 把已有值填到界面中

    def _page(self):  # 创建可以滚动的一页表单
        """内容可以滚动，底部保存按钮始终留在面板内。"""  # 只有表单部分滚动，保存键留在外面
        content = QWidget()  # 把这一页的内容放进独立控件
        content.setObjectName('SettingsContent')  # 让主题样式识别表单内容区
        form = QFormLayout(content)  # 用两列排放字段名和输入控件
        form.setContentsMargins(4, 20, 12, 12)  # 给页边和顶部留出空白
        form.setSpacing(14)  # 让相邻设置项之间留出间距
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)  # 允许输入区随窗口宽度伸展
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)  # 空间不够时把长行分开显示
        scroll = QScrollArea()  # 给长表单套上滚动区
        scroll.setObjectName('SettingsScroll')  # 应用设置页专用的滚动区样式
        scroll.setWidgetResizable(True)  # 让表单宽度跟随可见区域
        scroll.setWidget(content)  # 装入刚创建的内容容器
        return scroll, form  # 外层负责切页，表单用来继续添加设置项

    def _percent(self, minimum, maximum, value):  # 创建显示百分数的缩放输入框
        spin = QSpinBox()  # 使用只接受整数的数值框
        spin.setButtonSymbols(QSpinBox.NoButtons)  # 隐藏右侧的小箭头
        spin.setAlignment(Qt.AlignCenter)  # 把百分数显示在输入框中间
        spin.setRange(minimum, maximum)  # 各项采用自己的缩放上下限
        spin.setSingleStep(5)  # 每次调整五个百分点
        spin.setSuffix(' %')  # 在数字后标出百分号
        spin.setValue(round(value * 100))  # 把保存的倍率转换成百分数
        return spin  # 交给对应的滑动条配合使用

    def _build_ui(self):  # 依次创建设置页和底部操作区
        layout = QVBoxLayout(self)  # 从上到下排列各部分
        layout.setContentsMargins(0, 0, 0, 0)  # 外围弹层已经留白，这里贴边排版
        layout.setSpacing(14)  # 分隔标题、标签页和操作按钮
        title = QLabel('设置')  # 设置面板的标题
        title.setObjectName('OverlayTitle')  # 复用其他弹层的标题样式
        layout.addWidget(title)  # 把标题放到面板最上方
        self.tabs = QTabWidget()  # 用标签页分开常规设置和密钥
        layout.addWidget(self.tabs, 1)  # 多出来的高度留给表单
        general, form = self._page()  # 创建第一张可以滚动的表单
        self.tabs.addTab(general, '外观与工作区')  # 把外观和目录设置放在一起
        self.theme_combo = QComboBox()  # 提供主题选择框
        self.theme_combo.addItem('浅色模式', 'light')  # 界面显示浅色，保存时写入 light
        self.theme_combo.addItem('深色模式', 'dark')  # 界面显示深色，保存时写入 dark
        self.theme_combo.setCurrentIndex(1 if self.settings.get('theme') == 'dark' else 0)  # 默认选中用户当前的主题
        form.addRow('主题', self.theme_combo)  # 把主题选择放在首行
        self.font_spin = self._percent(80, 150, settings.font_scale(self.settings))  # 界面字号可调整到 80% 至 150%
        self.chat_spin = self._percent(80, 160, settings.chat_scale(self.settings))  # 聊天文字允许单独放大到 160%
        self.ui_spin = self._percent(85, 125, settings.ui_scale(self.settings))  # 控件与间距的范围更窄
        for label, spin in [('界面字号', self.font_spin), ('聊天字号', self.chat_spin),  # 依次给两种字号配滑动条
                            ('控件与间距', self.ui_spin)]:  # 控件尺寸也使用相同的操作方式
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
        reset = QPushButton('恢复默认大小')  # 增加一键恢复大小的入口
        reset.clicked.connect(self._reset_sizes)  # 点击后让三项回到原始倍率
        reset_row = QHBoxLayout()  # 单独用一行放重置按钮
        reset_row.addStretch()  # 把前面的空白撑开
        reset_row.addWidget(reset)  # 重置按钮靠右显示
        form.addRow(reset_row)  # 放到预览区下方
        row = QHBoxLayout()  # 给目录输入框和浏览按钮准备一行
        self.dir_input = QLineEdit(self.settings.get('working_dir', str(Path.home())))  # 默认显示现有目录，没设时用用户主目录
        browse = QPushButton('选择…')  # 提供文件夹选择入口
        browse.clicked.connect(self._pick_dir)  # 打开系统目录选择器
        row.addWidget(self.dir_input, 1)  # 目录较长，输入框占满剩余空间
        row.addWidget(browse)  # 选择按钮紧挨输入框
        form.addRow('工作目录', row)  # 标明这条路径是工作的起点
        self.auto_approve = QCheckBox('自动批准文件写入与修改')  # 允许用户选择是否自动同意文件改动
        self.auto_approve.setChecked(bool(self.settings.get('auto_approve_writes')))  # 按当前设置恢复勾选状态
        form.addRow('', self.auto_approve)  # 复选框自带文字，无需额外行名
        hint = QLabel('文件工具限于工作目录。执行命令需逐次确认，命令可以访问目录外的文件和网络。')  # 说明文件工具的范围与运行命令的风险
        hint.setWordWrap(True)  # 较长的权限提示自动折行
        hint.setObjectName('OverlayBody')  # 使用较轻的说明文字样式
        form.addRow(hint)  # 把提示放在权限设置下方
        keys_page, key_form = self._page()  # 单独准备密钥表单
        self.tabs.addTab(keys_page, '模型密钥')  # 让用户从第二个标签页管理密钥
        self.key_inputs = {}  # 保存服务商和对应输入框的关系
        for provider, label in PROVIDER_LABELS.items():  # 为每家服务商创建一个输入项
            edit = QLineEdit(self.keys.get(provider, ''))  # 已有密钥时回填，没有就留空
            edit.setEchoMode(QLineEdit.Password)  # 用掩码遮住密钥内容
            edit.setPlaceholderText('输入 API Key')  # 空白时提示应填入什么
            key_form.addRow(label, edit)  # 用服务商名称标记输入项
            self.key_inputs[provider] = edit  # 保存时可以按服务商取出新值
        note = QLabel('密钥经 Windows DPAPI 加密保存在本机。有效卡密优先使用已开通的厂商线路，其他模型需个人密钥。')  # 说明本机加密存储和卡密适用范围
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
        cancel = QPushButton('取消')  # 提供放弃更改的入口
        cancel.clicked.connect(self.cancelled.emit)  # 直接通知外层取消，不写入设置
        save = QPushButton('保存设置')  # 创建保存按钮
        save.setObjectName('Primary')  # 用主题重点色突出保存操作
        save.clicked.connect(self._save)  # 保存前先检查表单
        buttons.addWidget(cancel)  # 左侧放取消按钮
        buttons.addWidget(save)  # 右侧放保存按钮
        layout.addLayout(buttons)  # 把操作区放在滚动区外
        self._preview()  # 按当前三个倍率显示初始预览

    def _preview(self):  # 即时显示本轮调整的大小
        """只预览尺寸，不在取消操作时写入配置或密钥。"""  # 预览只改界面，用户可以随时取消
        self.preview.setText(  # 用两种文字对比缩放效果
            f'<span style="font-size:{round(13 * self.font_spin.value() / 100)}px">界面文字预览</span><br>'  # 第一行按界面字号换算
            f'<span style="font-size:{round(16 * self.chat_spin.value() / 100)}px">这是一段聊天内容。</span>')  # 第二行单独演示聊天文字的大小
        self.preview.setMargin(round(12 * self.ui_spin.value() / 100))  # 用文字四周的留白演示间距缩放

    def _reset_sizes(self):  # 将三种大小恢复到默认值
        for spin in (self.font_spin, self.chat_spin, self.ui_spin):  # 依次取出字号和控件的百分比输入框
            spin.setValue(100)  # 全部设为原始大小，同时触发预览刷新

    def _pick_dir(self):  # 让用户从文件夹对话框选择工作位置
        path = QFileDialog.getExistingDirectory(self, '选择工作目录', self.dir_input.text())  # 从输入框里现有的路径开始浏览
        if path:  # 用户确实选了文件夹时
            self.dir_input.setText(path)  # 更新表单中的目录，暂不保存

    def _save(self):  # 检查目录并保存全部设置
        work = self.dir_input.text().strip()  # 去掉路径前后多余的空白
        if work and not Path(work).is_dir():  # 填写了路径却找不到这个目录时
            self.error_label.setText('工作目录不存在，请重新选择')  # 明确提示用户重新选择
            self.error_label.show()  # 显示刚才隐藏的错误提示
            return  # 先留在面板中等用户修正
        self.settings.update(theme=self.theme_combo.currentData(),  # 取出下拉框背后的主题标识
                             font_scale=self.font_spin.value() / 100,  # 把界面字号百分数还原为倍率
                             chat_scale=self.chat_spin.value() / 100,  # 分开保存聊天文字倍率
                             ui_scale=self.ui_spin.value() / 100,  # 保存控件和间距的倍率
                             working_dir=work or str(Path.home()),  # 目录留空时使用用户主目录
                             auto_approve_writes=self.auto_approve.isChecked())  # 记录用户是否同意自动修改文件
        try:  # 准备写入两类本机配置
            keystore.save_keys({p: e.text().strip() for p, e in self.key_inputs.items()})  # 按服务商收集密钥并去掉首尾空格
            settings.save(self.settings)  # 再保存主题、路径和权限等设置
        except OSError as exc:  # 文件读写出错时
            self.error_label.setText(f'保存失败：{exc}')  # 显示具体失败原因
            self.error_label.show()  # 让用户看见错误消息
            return  # 本次不发送保存成功通知
        self.saved.emit()  # 让主窗口应用刚保存的设置
