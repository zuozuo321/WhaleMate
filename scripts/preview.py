"""使用临时数据库和 Qt 原生窗口，生成报告所需截图。"""

from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.paths import ROOT
from database.store import Store
from ui.main_window import Window


def capture():
    app = QApplication([])
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setStyleSheet((ROOT / "ui/theme.qss").read_text(encoding="utf8"))
    out = ROOT / "docs/screens"
    out.mkdir(exist_ok=True)
    with TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "example.sqlite")
        w = Window(store, "demo")
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.resize(1280, 820)
        w.show()
        w.memory.history.setChecked(True)
        w.memory.query.setText("我喜欢什么？")
        for i, name in enumerate(("chat", "memory", "emotion", "settings", "small")):
            if i == 4:
                w.resize(880, 620)
            w.go(i % 4)
            QTest.qWait(240)
            image = w.grab()
            print(name, w.size(), image.devicePixelRatio())
            if name != "memory":
                image.save(str(out / (name + ".png")))
            image.scaledToWidth(860, Qt.SmoothTransformation).save(
                str(ROOT / "build" / (name + ".png"))
            )
        w.resize(1280, 820)
        w.go(1)
        w.roam.start()
        import time

        for _ in range(90):
            app.processEvents()
            time.sleep(0.012)
            if w.roam.stop is None:
                break
        w.timeline.tabs.setCurrentIndex(2)
        QTest.qWait(120)
        w.grab().scaledToWidth(860, Qt.SmoothTransformation).save(str(ROOT / "build/review.png"))
        w.timeline.tabs.setCurrentIndex(0)
        w.resize(860, 605)
        QTest.qWait(150)
        w.grab().scaledToWidth(860, Qt.SmoothTransformation).save(str(ROOT / "build/narrow.png"))
        w.close()
        store.db.close()


if __name__ == "__main__":
    capture()
