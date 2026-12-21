"""项目目录、会话分组和工作台菜单。"""

import os
from pathlib import Path

from ..i18n import english, tr
from PyQt5.QtCore import Qt, QSize, pyqtSignal
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from .sidebar_icons import sidebar_pixmap
from .styles import palette


def icon(name, theme, role="text"):
    return QIcon(sidebar_pixmap(name, palette(theme)[role], 18))


class RoundedMenu(QMenu):
    def __init__(self, parent, theme, title=""):
        super().__init__(title, parent)
        self.theme = theme
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMinimumWidth(188)

    def option(self, name, text, role="text"):
        return self.addAction(icon(name, self.theme, role), text)

    def submenu(self, name, text):
        menu = RoundedMenu(self, self.theme, text)
        menu.setIcon(icon(name, self.theme))
        self.addMenu(menu)
        return menu


def chat_title(item):
    title = item.get("title")
    empty = item.get("empty", not item.get("messages") and not item.get("renamed"))
    if not title or (empty and title == "新对话"):
        return tr("新对话")
    if title == "未命名对话" and not item.get("renamed"):
        return tr(title)
    return title


def project_paths(settings, items=()):
    # 老版本只保存最近目录。不要把默认的用户主目录自动变成项目。
    paths = settings.get("projects")
    if not isinstance(paths, list):
        recent = settings.get("recent_workdirs")
        paths = [settings.get("working_dir"), *(recent if isinstance(recent, list) else [])]
        paths = [p for p in paths if isinstance(p, str) and Path(p) != Path.home()]
    result = {}
    for value in [*paths, *(s.get("working_dir") for s in items)]:
        if isinstance(value, str) and Path(value).is_absolute():
            result.setdefault(Path(value), str(Path(value)))
    return list(result.values())


def project_name(settings, path):
    return settings.get("project_names", {}).get(path) or Path(path).name or path


def create_directory(name):
    if (not name or name in (".", "..") or name.endswith(".")
            or any(ch in '<>:"/\\|?*' or ord(ch) < 32 for ch in name)
            or os.path.isreserved(name)):
        raise ValueError(tr("请填写有效的项目名称，不要包含路径或特殊字符。"))
    path = Path.home() / name
    try:
        path.mkdir()
    except FileExistsError:
        raise ValueError(tr("该名称已存在。要使用已有文件夹，请点击「添加」。")) from None
    return str(path)


class NameForm(QWidget):
    """创建项目时可以使用已有文件夹，重命名对话时仅显示名称输入。"""
    cancelled = pyqtSignal()
    submitted = pyqtSignal(str, str)

    def __init__(self, theme, title, value="", project=False):
        super().__init__()
        self.setObjectName("NameForm")
        self.project = project
        self.source = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 0, 2, 4)
        layout.setSpacing(14)
        top = QHBoxLayout()
        heading = QLabel(title)
        heading.setObjectName("OverlayTitle")
        top.addWidget(heading, 1)
        close = QPushButton("×")
        close.setObjectName("CloseForm")
        close.setAccessibleName(tr("关闭"))
        close.clicked.connect(self.cancelled)
        top.addWidget(close)
        layout.addLayout(top)
        self.name = QLineEdit(value)
        self.name.setMaxLength(100)
        self.name.setPlaceholderText(tr("项目名称") if project else tr("对话名称"))
        self.name.addAction(icon("folder" if project else "edit", theme), QLineEdit.LeadingPosition)
        self.name.returnPressed.connect(self.submit)
        layout.addWidget(self.name)
        if project:
            layout.addWidget(QLabel(tr("源文件夹")))
            card = QFrame()
            card.setObjectName("SourceCard")
            col = QVBoxLayout(card)
            col.setContentsMargins(14, 18, 14, 18)
            col.setSpacing(10)
            self.location = QLabel()
            self.location.setTextFormat(Qt.PlainText)
            self.location.setObjectName("OverlayBody")
            self.location.setAlignment(Qt.AlignCenter)
            col.addWidget(self.location)
            self.browse = QPushButton(icon("folderplus", theme), tr("添加"))
            self.browse.setObjectName("BrowseFolder")
            self.browse.clicked.connect(self.pick)
            col.addWidget(self.browse, 0, Qt.AlignHCenter)
            layout.addWidget(card)
            self.name.textChanged.connect(self.refresh)
        self.error = QLabel()
        self.error.setObjectName("FormError")
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel = QPushButton(tr("取消"))
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self.cancelled)
        actions.addWidget(cancel)
        self.confirm = QPushButton(tr("创建项目") if project else tr("保存"))
        self.confirm.setObjectName("Primary")
        self.confirm.clicked.connect(self.submit)
        actions.addWidget(self.confirm)
        layout.addLayout(actions)
        if project:
            self.refresh()

    def refresh(self):
        dest = self.source or str(Path.home() / (self.name.text().strip() or tr("项目名称")))
        text = (tr("使用已有文件夹  ") if self.source else tr("新建于  ")) + dest
        self.location.setText(self.location.fontMetrics().elidedText(text, Qt.ElideMiddle, 415))
        self.location.setToolTip(dest)
        self.browse.setText(tr("移除选择") if self.source else tr("添加文件夹"))
        self.confirm.setText(tr("添加项目") if self.source else tr("创建项目"))

    def pick(self):
        if self.source:
            self.source = ""
        else:
            self.source = QFileDialog.getExistingDirectory(self, tr("添加已有文件夹"), str(Path.home()))
            if self.source and not self.name.text().strip():
                self.name.setText(Path(self.source).name or self.source)
        self.refresh()

    def submit(self):
        name = self.name.text().strip()
        try:
            if not name:
                raise ValueError(tr("请输入名称"))
            path = self.source
            if self.project:
                if path and not Path(path).is_dir():
                    raise ValueError(tr("文件夹不存在，请重新选择。"))
                if not path:
                    path = create_directory(name)
        except (OSError, ValueError) as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.submitted.emit(name, path)


class ElidedLabel(QLabel):
    def __init__(self, text):
        super().__init__(text)
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setToolTip(text)
        self.setAccessibleName(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        super().setText(self.fontMetrics().elidedText(self.accessibleName(), Qt.ElideRight, self.width()))

    def setText(self, text):
        self.setToolTip(text)
        self.setAccessibleName(text)
        super().setText(self.fontMetrics().elidedText(text, Qt.ElideRight, self.width()))


class SessionList(QListWidget):
    """目录行只负责展开和折叠，切换会话由子行触发。"""
    selected = pyqtSignal(str)
    collapsed = pyqtSignal(list)
    project_menu = pyqtSignal(str, object)

    def __init__(self):
        super().__init__()
        self.setObjectName("Sessions")
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(self.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.currentItemChanged.connect(self._selection)
        self.groups = {}
        self.folds = set()

    def _selection(self, item, previous):
        if item and item.data(Qt.UserRole):
            self.selected.emit(item.data(Qt.UserRole))

    def mousePressEvent(self, event):
        # 右键操作其他会话时不要切走当前会话或清空正在编辑的消息。
        if event.button() == Qt.RightButton:
            event.accept()
            return
        super().mousePressEvent(event)

    def _row(self, widget, sid=None):
        item = QListWidgetItem()
        item.setSizeHint(QSize(0, self.row_height))
        if sid:
            item.setData(Qt.UserRole, sid)
        else:
            item.setFlags(Qt.ItemIsEnabled)
        self.addItem(item)
        self.setItemWidget(item, widget)
        return item

    def _group(self, path, name):
        button = QPushButton()
        button.setObjectName("DirectoryButton")
        button.setToolTip(path)
        button.setAccessibleName(name)
        button.setCursor(Qt.PointingHandCursor)
        line = QHBoxLayout(button)
        line.setContentsMargins(8, 0, 8, 0)
        line.setSpacing(7)
        folder = QLabel()
        arrow = QLabel()
        for child in (folder, ElidedLabel(name), arrow):
            child.setAttribute(Qt.WA_TransparentForMouseEvents)
            line.addWidget(child, int(isinstance(child, ElidedLabel)))
        button.clicked.connect(lambda: self.toggle(path))
        button.setContextMenuPolicy(Qt.CustomContextMenu)
        button.customContextMenuRequested.connect(
            lambda pos: self.project_menu.emit(path, button.mapToGlobal(pos)))
        self._row(button)
        self.groups[path] = (button, folder, arrow, [])

    def toggle(self, path):
        self.folds.symmetric_difference_update([path])
        self._sync_group(path)
        self.collapsed.emit(sorted(self.folds))

    def _sync_group(self, path):
        button, folder, arrow, children = self.groups[path]
        folded = path in self.folds
        button.setAccessibleDescription(tr("展开") if folded else tr("收起"))
        folder.setPixmap(sidebar_pixmap("folder" if folded else "open",
                                        palette(self.theme)["folder_icon"], self.size_px))
        arrow.setPixmap(sidebar_pixmap("right" if folded else "down",
                                       palette(self.theme)["muted"], self.size_px))
        for child in children:
            child.setHidden(folded)

    def populate(self, settings, items, active, theme, factor, date_label):
        scroll = self.verticalScrollBar().value()
        self.blockSignals(True)
        self.clear()
        self.groups = {}
        self.theme = theme
        self.row_height = round(38 * factor)
        self.size_px = round(17 * factor)
        self.folds = set(settings.get("collapsed_projects", []))
        groups = {Path(p): [] for p in project_paths(settings, items)}
        chats = []
        for item in items:
            path = item.get("working_dir")
            if path:
                groups[Path(path)].append(item)
            else:
                chats.append(item)
        current = None
        for root, entries in [*groups.items(), (None, chats)]:
            if root:
                path = str(root)
                self._group(path, project_name(settings, path))
            else:
                header = QLabel(f"Chats ({len(chats)})" if english() else f"对话 ({len(chats)})")
                header.setObjectName("SectionTitle")
                header.setMargin(8)
                section = QWidget()
                line = QHBoxLayout(section)
                line.setContentsMargins(8, 0, 0, 0)
                line.setSpacing(0)
                symbol = QLabel()
                symbol.setPixmap(sidebar_pixmap("chats", palette(theme)["muted"], self.size_px))
                line.addWidget(symbol)
                line.addWidget(header, 1)
                self._row(section)
            for item in sorted(entries, key=lambda i: not i.get("pinned")):
                row = QWidget()
                row.setAttribute(Qt.WA_TransparentForMouseEvents)
                layout = QHBoxLayout(row)
                layout.setContentsMargins(26 if root else 10, 0, 8, 0)
                if item.get("pinned"):
                    pin = QLabel()
                    pin.setPixmap(sidebar_pixmap("pin", palette(theme)["muted"], self.size_px))
                    layout.addWidget(pin)
                title = ElidedLabel(chat_title(item))
                title.setObjectName("SessionTitle")
                date = QLabel(date_label(item["updated_at"]))
                date.setObjectName("SessionDate")
                layout.addWidget(title, 1)
                layout.addWidget(date)
                entry = self._row(row, item["id"])
                entry.setToolTip(chat_title(item))
                if root:
                    self.groups[path][-1].append(entry)
                if active == item["id"]:
                    current = entry
            if root:
                self._sync_group(path)
        self.setCurrentItem(current)
        self.verticalScrollBar().setValue(scroll)
        self.blockSignals(False)
