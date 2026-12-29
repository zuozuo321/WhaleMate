from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.paths import ROOT

PATHS = {
    "music": "M9 18V5l11-2v13M9 9l11-2M9 18a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0M20 16a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0",
    "wave": "M3 10v4M7.5 6v12M12 3v18M16.5 8v8M21 10v4",
    "play": "M6 4l13 8-13 8Z",
    "mobile": "M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2ZM11 18h2",
    "mic": "M9 5a3 3 0 0 1 6 0v6a3 3 0 1 1-6 0ZM5 10v1a7 7 0 1 0 14 0v-1M12 18v4M9 22h6",
    "search": "M16 16l5 5M18 10a8 8 0 1 0-16 0 8 8 0 0 0 16 0Z",
    "export": "M12 3v12M7 10l5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4",
    "copy": "M8 8h12v13H8ZM4 16H3V3h12v1",
    "clock": "M12 7v5l3 2M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z",
    "chat": "M20 11a8.5 8.5 0 0 1-12 8L3 21l1.7-5A8.5 8.5 0 1 1 20 11ZM8 10h8M8 14h5",
    "heart": "M12 21 4 13C-3 6 6-2 12 6c6-8 15 0 8 7Z",
    "book": "M5 3h14v18H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2ZM4 18h15M9 3v8l3-2 3 2V3",
    "settings": "M10 2h4l1 3 3 1 3 1v4l-2 1 2 3-2 4-4-1-1 4h-4l-1-4-4 1-2-4 2-3-2-2 1-4 4 0ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "add": "M12 5v14M5 12h14",
    "send": "M3 10 21 3l-7 18-3-8ZM11 13 21 3",
    "panel": "M3 4h18v16H3ZM15 4v16",
    "more": "M5 12h1m5 0h1m5 0h1",
    "redo": "M4 11a8 8 0 1 1 2 7M4 5v6h6",
    "list": "M3 5h18M3 12h18M3 19h18",
    "stop": "M6 6h12v12H6Z",
    "cloud": "M7 18h11a4 4 0 0 0 0-8 6 6 0 0 0-12-1 5 5 0 0 0 1 9Z",
    "pin": "M8 3h8l-1 6 4 5H5l4-5ZM12 14v7",
}


def icon(key, color="#577399"):
    from PySide6.QtGui import QPainter
    from PySide6.QtSvg import QSvgRenderer

    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{PATHS[key]}" stroke="{color}" stroke-width="1.9" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    pix = QPixmap(48, 48)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    QSvgRenderer(svg.encode()).render(p)
    p.end()
    return QIcon(pix)


def label(text="", name="", wrap=False):
    l = QLabel()
    l.setTextFormat(Qt.PlainText)
    l.setText(str(text))
    l.setObjectName(name)
    l.setWordWrap(wrap)
    return l


def button(text, fn=None, name="", key="", tip=""):
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    if key:
        b.setIcon(icon(key, "white" if name == "primary" else "#4975b7"))
        b.setIconSize(QSize(19, 19))
    if fn:
        b.clicked.connect(lambda: fn())
    b.setToolTip(tip)
    return b


def layout(parent=None, h=False, pad=0, gap=10):
    l = (QHBoxLayout if h else QVBoxLayout)(parent)
    l.setContentsMargins(*((pad,) * 4 if isinstance(pad, int) else pad))
    l.setSpacing(gap)
    return l


def box(name="card", h=False, pad=16, gap=10):
    w = QWidget()
    w.setObjectName(name)
    w.setAttribute(Qt.WA_StyledBackground)
    return w, layout(w, h, pad, gap)


def scroll(w):
    a = QScrollArea()
    a.setWidgetResizable(True)
    a.setWidget(w)
    a.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return a


def vector(name, w, h):
    a = QSvgWidget(str(ROOT / "assets" / name))
    a.setFixedSize(w, h)
    return a


def avatar(cfg, size=40):
    if cfg["avatar"]:
        pic = QPixmap(cfg["avatar"])
        if not pic.isNull():
            l = label()
            l.setFixedSize(size, size)
            l.setPixmap(pic.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            return l
    return vector("avatar.svg", size, size)


def confirm(parent, msg):
    return (
        QMessageBox.question(
            parent, "确认操作", msg, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        == QMessageBox.Yes
    )


def info(parent, msg):
    dlg = QMessageBox(parent)
    dlg.setWindowTitle("WhaleMate")
    dlg.setTextFormat(Qt.PlainText)
    dlg.setText(msg)
    dlg.exec()


def clear(l):
    while l.count():
        item = l.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())
