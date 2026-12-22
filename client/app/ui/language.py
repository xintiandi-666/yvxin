"""Keep fixed shell labels separate from user data and dynamic content."""  # 切换语言时只更新固定标签，用户输入保持原样
from PyQt5.QtCore import Qt  # 设置按钮的鼠标样式
from PyQt5.QtWidgets import QAbstractButton, QButtonGroup, QLabel, QPushButton  # 准备可单选的语言按钮和界面控件

from ..i18n import EN, english, tr  # 查英文词表并按当前语言翻译


def bind_shell(root, exclude=()):  # 记录界面里可以随语言切换的控件
    """Capture once, before populating projects, conversations or account data."""  # 在填入用户内容前只收集一次
    bindings = []  # 保存原中文和对应的更新方法
    for widget in root.findChildren((QLabel, QAbstractButton)):  # 遍历窗口里需要翻译的控件
        if widget in exclude:  # 排除由业务逻辑自行更新的控件
            continue  # 跳过这一个控件
        for source, setter in ((widget.text(), widget.setText),  # 取出按钮或标签原来的标题
                               (widget.toolTip(), widget.setToolTip),  # 鼠标悬停提示也要换语言
                               (widget.accessibleName(), widget.setAccessibleName)):  # 读屏软件读出的名称也跟着变
            if source in EN:  # 只登记词表中已有的固定文案
                bindings.append((setter, source))  # 把原文留下，切回中文时还能恢复

    def refresh():  # 用当前语言重画之前记下的文案
        for setter, source in bindings:  # 逐个取出原文和写回方法
            setter(tr(source))  # 翻译后写回原控件

    refresh()  # 按当前设置初始化显示
    return refresh  # 把刷新方法交给窗口留着下次调用


def language_buttons(parent, layout, handler):  # 在指定布局里放一组中英文按钮
    layout.setSpacing(7)  # 让两个按钮之间留出间隔
    buttons = QButtonGroup(parent)  # 同一时间只有一种语言能被选中
    for code, title in (("zh-CN", "中文"), ("en", "EN")):  # 分别准备语言代码和按钮上的文字
        button = QPushButton(title)  # 按钮名称用该语言自己的写法
        button.setObjectName("Chip")  # 沿用小标签样式
        button.setCursor(Qt.PointingHandCursor)  # 鼠标悬停时显示可以点击
        button.setCheckable(True)  # 允许按钮保持选中状态
        buttons.addButton(button, int(code == "en"))  # 把两个选项放在同一个互斥组
        button.setChecked(english() == (code == "en"))  # 标出当前正在使用的语言
        if handler:  # 有即时切换方法时才绑定点击事件
            button.clicked.connect(lambda _, lang=code: handler(lang))  # 记住每个按钮自己的语言代码
        layout.addWidget(button)  # 把按钮排到设置行里
    return buttons  # 外层保存设置时可以读取这一组按钮

