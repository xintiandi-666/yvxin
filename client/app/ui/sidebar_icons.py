"""工作台的线条图标，按当前主题着色，避免依赖系统符号字体。"""

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QPainter, QPixmap
from PyQt5.QtSvg import QSvgRenderer


PATHS = {
    "language": "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM3 12h18M12 3c-5 5-5 13 0 18 5-5 5-13 0-18Z",
    "back": "M20 12H4M11 5l-7 7 7 7",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0ZM15 15l6 6",
    "user": "M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21v-1a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v1",
    "right": "M9 5l7 7-7 7",
    "pin": "M14 2l8 8-3 1-5 5-1 5-10-10 5-1 5-5 1-3ZM8 16l-6 6",
    "edit": "M4 15l12-12 5 5-12 12-6 1ZM13 6l5 5",
    "copy": "M9 9h12v12H9ZM5 15H3V3h12v2",
    "delete": "M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7",
    "folderplus": "M21 10V8l-1-1h-8l-3-3H4L2 6v12l2 2h8M18 12v10M13 17h10",
    "computer": "M4 4h16v12H4ZM2 19h20",
    "clip": "M20 11.5 11 20.5a6 6 0 0 1-8.5-8.5l10-10a4 4 0 0 1 5.7 5.7l-10 10a2 2 0 0 1-2.8-2.8l9-9",
    "file": "M5 2h9l5 5v15H5ZM14 2v6h5M9 12h6M9 16h6",
    "sidebar": "M5 3.5h14a2 2 0 0 1 2 2v13a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2ZM9 4v16",
    "new": "M6 20l-3 1 1-4a9 9 0 1 1 4 3M12 8v8M8 12h8",
    "assistant": "M10 4C9 10 8 11 2 12c6 1 7 2 8 8 1-6 2-7 8-8-6-1-7-2-8-8ZM18 2v6m-3-3h6M19 16v5m-2.5-2.5h5",
    "models": "M12 2 2 7l10 5 10-5-10-5ZM2 12l10 5 10-5M2 17l10 5 10-5",
    "history": "M3 4v5h5M3.5 9a9 9 0 1 1 0 6M12 7v5l3.5 2",
    "folder": "M2 18V6a2 2 0 0 1 2-2h5l3 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2ZM3 10h18",
    "open": "M2 18V6a2 2 0 0 1 2-2h5l3 3h6a2 2 0 0 1 2 2M2 19l3-8h17l-3 8H2Z",
    "plus": "M12 4v16M4 12h16",
    "chats": "M5 3h11a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H8l-5 4V5a2 2 0 0 1 2-2ZM9 19h8l4 3V9",
    "card": "M4 5h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2ZM2 10h20M6 15h4",
    "settings": "M3 6h3m4 0h11M3 12h11m4 0h3M3 18h3m4 0h11M6 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0M14 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0M6 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
    "logout": "M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5M10 12h11m-5-5 5 5-5 5",
    "down": "M6 9l6 6 6-6",
    "appearance": "M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18ZM12 3v18M15 7v10M18 10v4",
}


def sidebar_pixmap(name: str, color: str, size: int) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<path fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" '
           f'stroke-linejoin="round" d="{PATHS[name]}"/></svg>')
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return pixmap
