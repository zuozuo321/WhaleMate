import logging
import sqlite3
import sys
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from app.paths import ROOT, data_dir
from database.store import Store
from ui.main_window import Window


def fail(kind, exc, tb):
    logging.error("异常类型 %s", kind.__name__)
    msg = (
        "无法读取或写入本地数据库。请检查磁盘空间、版本和备份。原文件不会自动覆盖。"
        if issubclass(kind, sqlite3.Error)
        else "操作失败，请检查本地文件和设置。"
    )
    QMessageBox.critical(None, "WhaleMate", msg)


def main():
    if getattr(sys,"frozen",False):
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        from pathlib import Path
        import os
        tools = Path(sys.executable).resolve().parent / "Audio/bin"
        if (tools / "ffmpeg.exe").is_file():
            os.environ["PATH"] = str(tools) + os.pathsep + os.environ.get("PATH", "")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setWindowIcon(QIcon(str(ROOT / "assets/whale.ico")))
    app.setStyleSheet((ROOT / "ui/theme.qss").read_text(encoding="utf8"))
    if "--offline-check" in sys.argv:
        from app.offline_check import verify_offline
        sys.exit(verify_offline())
    if "--audio-check" in sys.argv:
        from app.audio_verify import verify_audio
        sys.exit(verify_audio(app))
    if "--verify" in sys.argv:
        from app.verify import verify

        sys.exit(verify(app))
    sys.excepthook = fail
    normal = "personal" if getattr(sys, "frozen", False) else "dev"
    mode = "demo" if "--demo" in sys.argv else normal
    while True:
        root = data_dir(mode)
        logging.basicConfig(
            handlers=[
                RotatingFileHandler(
                    root / "app.log", maxBytes=200000, backupCount=2, encoding="utf8"
                )
            ],
            force=True,
            level=logging.WARNING,
        )
        store = Store(root / "whale.sqlite", mode=mode)
        win = Window(store, mode)
        win.show()
        if "--smoke" in sys.argv:
            QTimer.singleShot(1500, win.close)
        app.exec()
        store.db.close()
        if not getattr(win, "switch", False):
            break
        mode = normal if mode == "demo" else "demo"
        win.deleteLater()


if __name__ == "__main__":
    main()
