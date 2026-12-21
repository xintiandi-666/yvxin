"""输入区附件：选取时建立本地快照，发送时生成有大小上限的消息。"""

import base64
import codecs
from itertools import islice
from pathlib import Path

from ..i18n import english, tr
from PyQt5.QtCore import QBuffer, QIODevice, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QIcon, QImage, QImageReader, QPixmap
from PyQt5.QtWidgets import (QApplication, QFrame, QHBoxLayout,
                             QPlainTextEdit, QPushButton, QScrollArea, QWidget)

from .sidebar_icons import sidebar_pixmap
from .styles import palette


class MessageInput(QPlainTextEdit):
    image_pasted = pyqtSignal(QImage)
    paths_pasted = pyqtSignal(list)

    def canInsertFromMimeData(self, source):
        return (source.hasImage() or any(u.isLocalFile() for u in source.urls())
                or super().canInsertFromMimeData(source))

    def insertFromMimeData(self, source):
        if source.hasImage():
            image = source.imageData()
            if isinstance(image, QPixmap):
                image = image.toImage()
            if isinstance(image, QImage) and not image.isNull():
                self.image_pasted.emit(image)
                return
        paths = [u.toLocalFile() for u in source.urls() if u.isLocalFile()]
        if paths:
            self.paths_pasted.emit(paths)
        else:
            super().insertFromMimeData(source)


def _scaled(image, side):
    if max(image.width(), image.height()) > side:
        return image.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return image


def _image_url(image, limit):
    # 小截图保留 PNG 锐度。大图按本轮图片数分摊卡密代理 1 MiB 的请求额度。
    for fmt, side, quality in (("PNG", 1600, -1), ("JPEG", 1600, 87),
                               ("JPEG", 1152, 78), ("JPEG", 800, 70), ("JPEG", 512, 60)):
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        if _scaled(image, side).save(buf, fmt, quality) and buf.size() <= limit:
            data = base64.b64encode(buf.data()).decode("ascii")
            return f"data:image/{fmt.lower()};base64,{data}"
    raise ValueError(tr("图片过大，请减少图片数量或裁剪后再试"))


def image_from_url(url):
    try:
        return QImage.fromData(base64.b64decode(url.partition(",")[2]))
    except ValueError:
        return QImage()


def _snapshot(path):
    if path.is_dir():
        # 不跟随子目录读取文件，不把整棵目录或隐藏文件内容发送给模型。
        names = list(islice((p.name + ("/" if p.is_dir() else "") for p in path.iterdir()
                             if not p.name.startswith(".")), 81))
        listing = "\n".join(sorted(names[:80])) or "（无可见条目）"
        if len(names) > 80:
            listing += "\n…（仅列出前 80 项）"
        return "folder", listing
    if not path.is_file():
        raise ValueError(tr("请选择本地文件或文件夹"))
    if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}:
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        size = reader.size()
        if not size.isValid() or size.width() * size.height() > 40000000:
            raise ValueError(tr("图片尺寸过大或无法识别"))
        if max(size.width(), size.height()) > 1600:
            reader.setScaledSize(size.scaled(1600, 1600, Qt.KeepAspectRatio))
        image = reader.read()
        if image.isNull():
            raise ValueError(tr("无法读取图片，请换用 PNG 或 JPG"))
        return "image", image
    with path.open("rb") as stream:
        raw = stream.read(20001)
    if b"\0" in raw:
        return "file", "二进制文件，仅提供文件名，未附加内容。"
    try:
        text = codecs.getincrementaldecoder("utf-8-sig")().decode(raw[:20000], final=len(raw) <= 20000)
    except UnicodeDecodeError:
        return "file", "非 UTF-8 文件，仅提供文件名，未附加内容。"
    return "file", text + ("\n…（内容已截断）" if len(raw) > 20000 else "")


class AttachmentBar(QScrollArea):
    notice = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.items = []
        self.theme = "light"
        self.setObjectName("Attachments")
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        container = QWidget()
        container.setObjectName("AttachmentList")
        self.row = QHBoxLayout(container)
        self.row.setContentsMargins(1, 1, 1, 1)
        self.row.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setWidget(container)
        self.hide()

    def update_style(self, theme, factor):
        self.theme = theme
        self.setFixedHeight(round(44 * factor) + self.horizontalScrollBar().sizeHint().height() + 4)
        for item in self.items:
            self._set_icon(item)

    def _set_icon(self, item):
        if item["kind"] == "image":
            pixmap = QPixmap.fromImage(item["value"])
        else:
            pixmap = sidebar_pixmap(item["kind"], palette(self.theme)["folder_icon"], 20)
        item["label"].setIcon(QIcon(pixmap))

    def add_paths(self, paths):
        for raw in paths:
            path = Path(raw)
            if any(i["path"] == path for i in self.items):
                continue
            if len(self.items) >= 6:
                self.notice.emit(tr("每条消息最多添加 6 个附件"))
                break
            try:
                kind, value = _snapshot(path)
            except (OSError, ValueError) as exc:
                self.notice.emit(f"Cannot add {path.name}: {exc}" if english() else f"无法添加 {path.name}，{exc}")
                continue
            self._add(kind, value, path)

    def add_image(self, image):
        self._add("image", _scaled(image, 1600), None)

    def _add(self, kind, value, path):
        if len(self.items) >= 6:
            self.notice.emit(tr("每条消息最多添加 6 个附件"))
            return
        name = (path.name or str(path)) if path else tr("粘贴的图片")
        card = QFrame()
        card.setObjectName("Attachment")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(7, 3, 4, 3)
        layout.setSpacing(4)
        label = QPushButton()
        label.setObjectName("AttachmentName")
        label.setText(self.fontMetrics().elidedText(name, Qt.ElideMiddle, 132).replace("&", "&&"))
        label.setIconSize(QSize(32, 32) if kind == "image" else QSize(20, 20))
        item = dict(kind=kind, value=value, path=path, name=name, label=label, card=card)
        self.items.append(item)
        self._set_icon(item)
        tip = str(path or name)
        if kind == "image":
            tip += "\n" + tr("点击复制图片")
            label.setCursor(Qt.PointingHandCursor)
            label.clicked.connect(lambda: QApplication.clipboard().setImage(value))
        else:
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            label.setFocusPolicy(Qt.NoFocus)
            if kind == "folder":
                tip += "\n" + tr("仅发送顶层清单")
            elif value.endswith("未附加内容。") or value.endswith("（内容已截断）"):
                tip += "\n" + value.splitlines()[-1]
                self.notice.emit(f"{name} · {value.splitlines()[-1]}")
        card.setToolTip(tip)
        remove = QPushButton("×")
        remove.setObjectName("RemoveAttachment")
        remove.setAccessibleName(tr("移除 ") + name)
        remove.setToolTip(tr("移除附件"))
        remove.setCursor(Qt.PointingHandCursor)
        remove.clicked.connect(lambda: self._remove(item))
        layout.addWidget(label)
        layout.addWidget(remove)
        self.row.addWidget(card)
        self.show()

    def _remove(self, item):
        self.items.remove(item)
        self.row.removeWidget(item["card"])
        item["card"].deleteLater()
        self.setVisible(bool(self.items))

    def clear(self):
        for item in self.items[:]:
            self._remove(item)

    def prepare(self, root):
        result = []
        count = sum(i["kind"] == "image" for i in self.items)
        for item in self.items:
            path, kind = item["path"], item["kind"]
            part = dict(name=item["name"], kind=kind)
            if root and path and path.is_relative_to(root):
                part["relative"] = str(path.relative_to(root))
            if kind == "image":
                part["url"] = _image_url(item["value"], 540 * 1024 // count)
            else:
                part["context"] = item["value"]
            result.append(part)
        if sum(len(i.get("context", "").encode("utf8")) for i in result) > 24000:
            raise ValueError(tr("附件文本过长，请拆分发送或直接在工作目录中引用"))
        return result
