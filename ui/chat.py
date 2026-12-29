from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QMovie, QPixmap, QTextOption
from PySide6.QtWidgets import QApplication, QMenu, QPlainTextEdit, QSizePolicy, QTextEdit, QWidget

from app.paths import ROOT
from ui.common import avatar, box, button, clear, label, layout, scroll, vector


class Input(QPlainTextEdit):
    submit = Signal()

    def __init__(self, shortcut):
        super().__init__()
        self.shortcut = shortcut
        self.setObjectName("input")
        self.setPlaceholderText("和大肥鱼聊聊今天的事…")
        self.setStyleSheet("font-size:15px;")
        self.setFixedHeight(54)
        self.textChanged.connect(self.fit)
        self.composing = False

    def fit(self):
        self.setFixedHeight(
            min(
                148,
                max(
                    54, 14 + int(self.document().size().height()) * self.fontMetrics().lineSpacing()
                ),
            )
        )

    def inputMethodEvent(self, event):
        self.composing = bool(event.preeditString())
        super().inputMethodEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not self.composing:
            if event.modifiers() == (
                Qt.NoModifier if self.shortcut == "Enter" else Qt.ControlModifier
            ):
                if not event.isAutoRepeat():
                    self.submit.emit()
                return
        super().keyPressEvent(event)


class Bubble(QTextEdit):
    def text(self):
        return self.toPlainText()

    def setText(self, text):
        self.setPlainText(text)

    def wheelEvent(self, event):
        event.ignore()

    def __init__(self, text, user, font):
        super().__init__()
        self.setReadOnly(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.document().setDocumentMargin(0)
        self.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)

        self.setStyleSheet(
            f"font-size:{font}px;color:{'white' if user else '#233955'};background:{'#4e85f2' if user else 'white'};border:none;border-radius:14px;border-top-{'right' if user else 'left'}-radius:4px;padding:12px 16px;"
        )
        self.setText(text)
        self.setMinimumWidth(38)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def fit(self, maximum):
        doc = self.document()
        doc.setDefaultFont(self.font())
        opt = doc.defaultTextOption()
        opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        doc.setDefaultTextOption(opt)
        doc.setTextWidth(maximum - 34)
        width = min(maximum, int(doc.idealWidth()) + 48)
        self.setFixedWidth(width)
        doc.setTextWidth(width - 33)
        self.setFixedHeight(int(doc.size().height()) + 29)

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        menu.addAction("复制消息", lambda: QApplication.clipboard().setText(self.text()))
        if self.textCursor().hasSelection():
            menu.addAction("复制选中内容", self.copy)
        menu.exec(event.globalPos())


class Chat(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.cfg = c = win.store.cfg
        self.bubbles = []
        self.welcome = None
        self.follow = True
        self.last_time = 0
        self.count = 100
        whole = layout(self, True, gap=0)
        col = layout(gap=0)
        whole.addLayout(col, 1)
        head, row = box("head", True, (24, 15, 16, 15), 12)
        row.addWidget(avatar(c, 46))
        txt = layout(gap=3)
        row.addLayout(txt, 1)
        txt.addWidget(label(c["name"], "title"))
        self.status = label("●  离线规则 · 本地运行", "muted")
        txt.addWidget(self.status)
        row.addWidget(button("", self.options, key="more", tip="会话选项"))
        self.toggle_button = button("", self.toggle, key="panel", tip="收起或展开角色状态")
        row.addWidget(self.toggle_button)
        col.addWidget(head)
        page, self.thread = box("body", pad=(24, 16, 24, 18), gap=16)
        self.thread.setAlignment(Qt.AlignTop)
        self.area = scroll(page)
        self.bar = self.area.verticalScrollBar()
        self.bar.valueChanged.connect(self.track)
        self.bar.rangeChanged.connect(self.bottom)
        col.addWidget(self.area, 1)
        foot = layout(pad=(22, 0, 22, 16), gap=6)
        col.addLayout(foot)
        self.findings = button("查看候选音源", lambda: win.music.open_results(), "soft")
        self.findings.hide()
        foot.addWidget(self.findings)
        self.songcard, card = box("card", True, 6, 4)
        self.songtitle = label("", "tag", True)
        card.addWidget(self.songtitle, 1)
        card.addWidget(button("重播", lambda: win.music.listen(win.music.track, 0), "small"))
        card.addWidget(button("导出", lambda: win.music.export(), "small"))
        card.addWidget(button("整首", lambda: win.music.action("full", ""), "small"))
        card.addWidget(button("分轨", lambda: win.go(4), "small"))
        card.addWidget(button("取消", lambda: win.music.cancel(), "small"))
        self.songcard.hide()
        foot.addWidget(self.songcard)
        win.audio.bar(self, foot)
        actions = layout(h=True)
        foot.addLayout(actions)
        self.retry = button("重新生成", win.retry, "small", "redo")
        actions.addWidget(self.retry)
        self.hits = button("本轮记忆", win.hits, "small", "book")
        actions.addWidget(self.hits)
        actions.addStretch()
        self.note = label("", "muted")
        actions.addWidget(self.note)
        edit, v = box(pad=(16, 12, 12, 10), gap=2)
        foot.addWidget(edit)
        self.edit = Input(c["shortcut"])
        self.edit.setPlaceholderText("和" + c["name"] + "聊聊今天的事…")
        self.edit.submit.connect(win.send)
        v.addWidget(self.edit)
        row = layout(h=True)
        v.addLayout(row)
        row.addWidget(label(c["shortcut"] + " 发送    Shift + Enter 换行", "muted"))
        row.addStretch()
        self.stop = button("停止生成", win.cancel, "danger", "stop")
        self.stop.hide()
        row.addWidget(self.stop)
        self.send_btn = button(" 发送", win.send, "primary", "send")
        row.addWidget(self.send_btn)
        side, self.panel = box("body", pad=(0, 18, 18, 18), gap=14)
        self.side = scroll(side)
        self.side.setFixedWidth(298)
        whole.addWidget(self.side)
        self.manual = None

    def options(self):
        m = QMenu(self)
        m.addAction("重命名会话", self.win.rename)
        m.addAction("删除会话", self.win.remove)
        m.exec(self.mapToGlobal(self.rect().topLeft() + self.area.geometry().topRight()))

    def toggle(self):
        self.manual = not self.side.isVisible()
        self.side.setVisible(self.manual)
        QTimer.singleShot(0, self, self.fit)

    def resizeEvent(self, event):
        self.toggle_button.setEnabled(self.width() >= 800)
        if self.width() < 800:
            self.side.hide()
            self.manual = None
        elif self.manual is None:
            self.side.setVisible(self.width() >= 890)
        QTimer.singleShot(0, self, self.fit)
        super().resizeEvent(event)

    def fit(self):
        if self.welcome:
            art, pad, buttons = self.welcome
            compact = self.area.viewport().height() < 420
            pad.setVisible(not compact)
            self.thread.setSpacing(8 if compact else 16)
            if art.objectName() == "welcome":
                art.setFixedSize(96, 79) if compact else art.setFixedSize(160, 132)
            buttons.setDirection(buttons.Direction.LeftToRight if compact and self.width() > 535
                                 else buttons.Direction.TopToBottom)
        for b in self.bubbles:
            b.fit(max(140, int(self.area.viewport().width() * 0.69)))
        self.bottom()

    def track(self, value):
        self.follow = value >= self.bar.maximum() - 28

    def bottom(self, *args):
        if self.follow:
            self.bar.setValue(0 if self.welcome else self.bar.maximum())

    def show_rows(self, rows):
        clear(self.thread)
        self.bubbles = []
        self.welcome = None
        self.last_time = 0
        self.thread.setSpacing(16)
        if len(rows) >= self.count:
            self.thread.addWidget(
                button("查看更早的消息", self.win.older, "soft"), 0, Qt.AlignCenter
            )
        if not rows:
            pad = QWidget()
            pad.setFixedHeight(24)
            self.thread.addWidget(pad)
            # 使用项目吉祥物的立体渲染图，允许自定义角色沿用自己的头像。
            image = QPixmap(str(ROOT / "assets" / "welcome.png"))
            if self.cfg.get("avatar") or image.isNull():
                art = avatar(self.cfg, 120)
            else:
                art = label("", "welcome")
                image.setDevicePixelRatio(3)
                art.setPixmap(image)
                art.setFixedSize(160, 132)
                art.setScaledContents(True)
            self.thread.addWidget(art, 0, Qt.AlignHCenter)
            self.thread.addWidget(
                label("你好，我是" + self.cfg["name"], "title"), 0, Qt.AlignCenter
            )
            self.thread.addWidget(label("今天有什么想分享的？", "muted"), 0, Qt.AlignCenter)
            group = QWidget()
            buttons = layout(group, pad=0, gap=10)
            self.thread.addWidget(group, 0, Qt.AlignHCenter)
            self.welcome = art, pad, buttons
            for s in ["你会游泳吗？", "我今天很开心", "你记得我喜欢什么吗？"]:
                buttons.addWidget(
                    button(s, lambda s=s: self.edit.setPlainText(s), "soft"), 0, Qt.AlignCenter
                )
        for r in rows:
            self.append(r)
        self.follow = True
        QTimer.singleShot(0, self, self.fit)
        self.bottom()

    def append(self, r):
        if r["created"] - self.last_time > 300:
            d = datetime.fromtimestamp(r["created"])
            self.thread.addWidget(
                label(d.strftime("%m 月 %d 日     %H:%M"), "muted"), 0, Qt.AlignCenter
            )
        self.last_time = r["created"]
        user = r["role"] == "user"
        frame, h = box("", True, 0, 10)
        self.thread.addWidget(frame)
        if user:
            h.addStretch()
        else:
            h.addWidget(avatar(self.cfg, 38), 0, Qt.AlignTop)
        col = layout(gap=6)
        h.addLayout(col)
        if not user:
            self.origin = label(self.cfg["name"] + "   ·   " + r["kind"], "muted")
            meta = layout(h=True, gap=5)
            meta.addWidget(self.origin)
            if r["kind"] in ("模型", "离线规则") and r.get("reusable"):
                meta.addWidget(button(" 朗读", lambda: self.win.audio.read(r), "micro", "wave"))
            if r.get("id"):
                meta.addWidget(button("", lambda: QApplication.clipboard().setText(r["content"]),
                                      "micro", "copy", "复制这条消息"))
            meta.addStretch()
            col.addLayout(meta)
        b = Bubble(r["content"], user, self.cfg["font"])
        col.addWidget(b, 0, Qt.AlignRight if user else Qt.AlignLeft)
        self.bubbles.append(b)
        b.fit(max(140, int(self.area.viewport().width() * 0.69)))
        if user:
            me = label("我")
            me.setAlignment(Qt.AlignCenter)
            me.setFixedSize(38, 38)
            me.setStyleSheet(
                "border-radius:19px;background:#d9e7ff;color:#3565be;font-weight:bold;"
            )
            h.addWidget(me, 0, Qt.AlignTop)
        else:
            h.addStretch()
            if r.get("sticker"):
                pic = label()
                file = str(ROOT / "assets/stickers" / r["sticker"])
                if file.lower().endswith(".gif"):
                    movie = QMovie(file, parent=pic)
                    if movie.isValid():
                        pic.setMovie(movie)
                        movie.setScaledSize(
                            QPixmap(file).size().scaled(110, 86, Qt.KeepAspectRatio)
                        )
                        movie.start()
                else:
                    pm = QPixmap(file)
                    if not pm.isNull():
                        pic.setPixmap(
                            pm.scaled(110, 86, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                        )
                col.addWidget(pic)
        return b
