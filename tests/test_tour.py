"""导览只负责切页，必须保留当前会话、草稿和课堂记忆。"""

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QScrollArea

from app.paths import ROOT
from ui.main_window import Window
from ui.tour import Tour


@pytest.fixture
def classroom(s):
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet((ROOT / "ui/theme.qss").read_text(encoding="utf8"))
    w = Window(s, "demo")
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.resize(828, 592)
    w.show()
    QTest.qWait(50)
    yield w
    w.close()
    w.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


def show_tour(window):
    guide = Tour(window)
    guide.setAttribute(Qt.WA_DontShowOnScreen)
    guide.show()
    QTest.qWait(30)
    return guide


def test_guide_navigation_preserves_chat(classroom):
    w = classroom
    assert any(b.text().strip() == "功能导览" for b in w.findChildren(QPushButton))
    w.chat.edit.setPlainText("保留未发送的草稿")
    before = (w.cid, w.store.turn, len(w.store.chats()), len(w.store.facts()))
    for name, index in [
        ("记忆中心", 1),
        ("情感中心", 2),
        ("音乐与翻唱", 4),
        ("声音工坊", 5),
        ("角色设置", 3),
        ("聊天", 0),
    ]:
        guide = show_tour(w)
        link = next(
            b for b in guide.findChildren(QPushButton) if b.accessibleName() == "打开" + name
        )
        link.click()
        assert w.tabs.currentIndex() == index and w.nav[index].isChecked()
        if index == 3:
            tabs = w.settings.tabs
            assert tabs.tabText(tabs.currentIndex()) == "角色"
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    assert not w.findChildren(Tour)
    assert w.chat.edit.toPlainText() == "保留未发送的草稿"
    assert (w.cid, w.store.turn, len(w.store.chats()), len(w.store.facts())) == before
    assert not w.job and not w.audio.jobs


def test_guide_small_window_and_cancel(classroom):
    w = classroom
    guide = show_tour(w)
    assert guide.height() <= w.height() and guide.width() <= w.width()
    area = guide.findChild(QScrollArea)
    assert area.horizontalScrollBar().maximum() == 0
    assert area.verticalScrollBar().maximum() == 0
    links = [b for b in guide.findChildren(QPushButton) if b.text() == "打开"]
    assert len(links) == 6
    for link in links:
        area.ensureWidgetVisible(link, 0, 0)
        assert area.viewport().rect().contains(link.mapTo(area.viewport(), link.rect().center()))
    QTest.keyClick(guide, Qt.Key_Escape)
    assert w.tabs.currentIndex() == 0
