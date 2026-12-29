from app.version import VERSION
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QInputDialog,
    QListWidget,
    QLineEdit,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QStackedWidget,
)

from core import emotion, memory
from ui.chat import Chat
from ui.common import box, button, confirm, label, layout, vector
from ui.emotion_page import EmotionPage
from ui.memory_page import MemoryPage
from ui.panel import panel
from ui.roaming import Roaming
from ui.session import Session
from ui.settings import Settings
from ui.timeline import Timeline


class Window(Session, QMainWindow):
    def __init__(self, store, mode):
        super().__init__()
        self.store, self.mode = store, mode
        with store.db:
            store.maintain()
        self.init_session()
        self.demo = mode == "demo"
        if self.demo:
            from app.demo import seed

            seed(store)
            store.cfg["online"] = False
        self.cid = store.chats()[0]["id"]
        self.setWindowTitle(
            f"大肥鱼情感伙伴   WhaleMate   V{VERSION}" + ("  ·  虚构演示" if self.demo else "")
        )
        self.setMinimumSize(828, 592)
        size = QApplication.primaryScreen().availableGeometry()
        self.resize(min(size.width() - 24, 1280), min(size.height() - 56, 820))
        root, h = box("body", True, 0, 0)
        self.setCentralWidget(root)
        side, v = box("side", pad=(14, 20, 14, 18), gap=6)
        side.setFixedWidth(214)
        h.addWidget(side)
        logo = layout(h=True, pad=(2, 0, 0, 18), gap=5)
        logo.addWidget(vector("whale.svg", 49, 37))
        logo.addWidget(label("WhaleMate", "brand"), 1)
        v.addLayout(logo)
        self.tabs = QStackedWidget()
        h.addWidget(self.tabs, 1)
        self.nav = []
        for i, (title, key) in enumerate(
            zip(
                ["聊天", "记忆中心", "情感中心", "设置", "音乐与翻唱", "声音工坊"],
                ["chat", "book", "heart", "settings", "music", "wave"],
            )
        ):
            b = button("   " + title, lambda i=i: self.go(i), "nav", key)
            b.setCheckable(True)
            self.nav.append(b)
        # 内部编号保持兼容，设置排在主功能之后。
        for index in (0, 1, 2, 4, 5, 3):
            v.addWidget(self.nav[index])
        v.addSpacing(10)
        v.addWidget(button("   新建会话", self.create, "soft", "add"))
        v.addSpacing(12)
        self.lookup = QLineEdit()
        self.lookup.setObjectName("lookup")
        self.lookup.setPlaceholderText("搜索会话和消息")
        self.lookup.setClearButtonEnabled(True)
        self.lookup.setMaxLength(100)
        self.find_timer = QTimer(self)
        self.find_timer.setSingleShot(True)
        self.find_timer.timeout.connect(self.refresh_list)
        self.lookup.textChanged.connect(lambda: self.find_timer.start(180))
        self.lookup.returnPressed.connect(self.open_first)
        v.addWidget(self.lookup)
        self.no_results = label("没有匹配的会话", "muted")
        self.no_results.hide()
        v.addWidget(self.no_results)
        self.list = QListWidget()
        self.list.setObjectName("history")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda item: self.select(item.data(Qt.UserRole)))
        self.list.itemDoubleClicked.connect(lambda item: self.rename())
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.options)
        v.addWidget(self.list, 1)
        self.connection = label("●   离线演示" if self.demo else "●   离线规则", "tag")
        v.addWidget(self.connection)
        v.addWidget(
            button("返回日常空间" if self.demo else "进入课堂演示", self.change_space, "small")
        )
        from ui.audio import Audio
        from ui.music import Studio, Music

        self.audio = Audio(self)
        self.chat = Chat(self)
        self.music = Music(self)
        self.music.restore()
        self.studio = Studio(self)
        self.tabs.addWidget(self.chat)
        self.memory = MemoryPage(self)
        self.emotion = EmotionPage(self)
        self.settings = Settings(self)
        self.roam = Roaming(self)
        self.timeline = Timeline(self)
        self.chat.edit.textChanged.connect(self.roam.cancel)
        for page in (self.timeline, self.emotion, self.settings, self.music.page, self.studio.page):
            self.tabs.addWidget(page)
        self.refresh()
        self.go(0)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.maintenance)
        self.timer.start(60000)
        from ui.mobile import Mobile
        self.mobile = Mobile(self)
        if not self.demo:
            v.addWidget(button(" 手机协同", self.mobile.panel, "soft", "mobile"))
        else:
            v.addWidget(button(" 功能导览", self.tour, "soft", "play"))
        self.audio.preheat()

    def tour(self):
        from ui.tour import Tour
        Tour(self).exec()

    def open_first(self):
        self.refresh_list()
        if self.list.count():
            self.select(self.list.item(0).data(Qt.UserRole))

    def maintenance(self):
        with self.store.db:
            self.store.maintain()
        self.update_panel()

    def options(self, pos):
        item = self.list.itemAt(pos)
        if item:
            self.select(item.data(Qt.UserRole))
            m = QMenu(self)
            m.addAction("重命名", self.rename)
            m.addAction("删除", self.remove)
            m.exec(self.list.viewport().mapToGlobal(pos))

    def change_space(self):
        self.timer.stop()
        self.switch = True
        self.close()

    def go(self, i):
        if i and (self.audio.mic or self.audio.loop):
            self.audio.discard()
        for j, b in enumerate(self.nav):
            b.setChecked(i == j)
        self.tabs.setCurrentIndex(i)
        if i in (1, 2):
            self.tabs.currentWidget().refresh()

    def refresh_list(self):
        self.find_timer.stop()
        self.list.clear()
        for row in self.store.chats(self.lookup.text().strip()):
            item = QListWidgetItem(row["title"])
            item.setToolTip(row["title"][:80])
            item.setData(Qt.UserRole, row["id"])
            self.list.addItem(item)
            if row["id"] == self.cid:
                self.list.setCurrentItem(item)
        self.no_results.setVisible(not self.list.count())

    def refresh(self):
        self.refresh_list()
        rows = self.store.history(self.cid, self.chat.count)
        self.last = next((r for r in reversed(rows) if r["role"] == "user"), None)
        self.chat.show_rows(rows)
        self.busy()
        self.update_panel()

    def update_panel(self):
        panel(
            self.chat,
            emotion.current(self.store, self.store.now()),
            [r for r in self.store.live_facts() if r["status"] == "有效"]
            if self.store.cfg["memory"]
            else [],
        )

    def create(self):
        self.select(self.store.create())

    def select(self, cid):
        self.lookup.clear()
        self.cancel()
        self.cid = cid
        self.music.restore()
        self.chat.count = 100
        self.chat.edit.clear()
        self.refresh()
        self.go(0)

    def rename(self):
        self.cancel()
        title, ok = QInputDialog.getText(
            self, "重命名", "会话名称",
            text=next((r["title"] for r in self.store.chats() if r["id"] == self.cid), "")
        )
        if ok and title.strip():
            self.store.rename(self.cid, title.strip()[:60])
            self.refresh()

    def remove(self):
        if confirm(self, "删除本会话及其消息？关联经历将撤回，提取的事实需重新确认。"):
            self.cancel()
            self.store.delete(self.cid)
            self.select(self.store.chats()[0]["id"])

    def older(self):
        if self.job:
            return
        old = self.chat.bar.maximum()
        self.chat.count += 100
        self.refresh()
        QTimer.singleShot(70, lambda: self.chat.bar.setValue(self.chat.bar.maximum() - old))

    def rebuild(self):
        old = self.chat
        self.chat = Chat(self)
        self.chat.edit.textChanged.connect(self.roam.cancel)
        self.chat.edit.setPlainText(old.edit.toPlainText())
        self.tabs.removeWidget(old)
        old.deleteLater()
        self.tabs.insertWidget(0, self.chat)
        self.refresh()

    def clear_memories(self):
        if confirm(self, "永久删除此空间所有记忆（包括替代记录）并隔离旧上下文？聊天历史仍可见。"):
            self.cancel()
            with self.store.db:
                memory.forget(self.store)
            self.refresh()
            self.memory.refresh()
