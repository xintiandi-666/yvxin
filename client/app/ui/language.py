"""Keep fixed shell labels separate from user data and dynamic content."""
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QAbstractButton, QButtonGroup, QLabel, QPushButton

from ..i18n import EN, english, tr


def bind_shell(root, exclude=()):
    """Capture once, before populating projects, conversations or account data."""
    bindings = []
    for widget in root.findChildren((QLabel, QAbstractButton)):
        if widget in exclude:
            continue
        for source, setter in ((widget.text(), widget.setText),
                               (widget.toolTip(), widget.setToolTip),
                               (widget.accessibleName(), widget.setAccessibleName)):
            if source in EN:
                bindings.append((setter, source))

    def refresh():
        for setter, source in bindings:
            setter(tr(source))

    refresh()
    return refresh


def language_buttons(parent, layout, handler):
    layout.setSpacing(7)
    buttons = QButtonGroup(parent)
    for code, title in (("zh-CN", "中文"), ("en", "EN")):
        button = QPushButton(title)
        button.setObjectName("Chip")
        button.setCursor(Qt.PointingHandCursor)
        button.setCheckable(True)
        buttons.addButton(button, int(code == "en"))
        button.setChecked(english() == (code == "en"))
        if handler:
            button.clicked.connect(lambda _, lang=code: handler(lang))
        layout.addWidget(button)
    return buttons

