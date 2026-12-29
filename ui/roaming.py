import logging
import time
from threading import Event, Thread

from PySide6.QtCore import QEvent, QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication

from core import review


class Roaming(QObject):
    ready = Signal(int, object)

    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.ticket = 0
        self.stop = None
        self.status = "等待新经历"
        self.last = time.monotonic()
        self.ready.connect(self.submit)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(15000)
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() in (
            QEvent.MouseButtonPress,
            QEvent.KeyPress,
            QEvent.Wheel,
            QEvent.MouseMove,
            QEvent.InputMethod,
            QEvent.TouchBegin,
        ):
            self.last = time.monotonic()
            if self.stop and self.snap["auto"]:
                self.cancel()
        return False

    def poll(self):
        if (
            time.monotonic() - self.last >= 180
            and not self.stop
            and not self.w.job and not self.w.audio.busy()
            and not self.w.settings.running
        ):
            self.start(True)

    def cancel(self):
        self.last = time.monotonic()
        self.ticket += 1
        if self.stop:
            self.stop.set()
            self.stop = None
            self.status = "本次漫游已取消"
            self.show_status()

    def show_status(self):
        if hasattr(self.w, "timeline"):
            self.w.timeline.status.setText(self.status)

    def start(self, auto=False):
        if self.stop or self.w.audio.busy() or self.w.job or self.w.settings.running:
            self.status = "已有任务运行中"
            self.show_status()
            return
        snap = review.snapshot(self.w.store, auto)
        if not snap:
            if not auto:
                self.status = "记忆已关闭"
                self.show_status()
            return
        self.ticket += 1
        self.stop = Event()
        self.snap = snap
        self.status = "正在整理本地证据…"
        self.show_status()
        Thread(
            target=self.work, args=(self.ticket, snap, self.stop, self.w.demo), daemon=True
        ).start()

    def work(self, n, snap, stop, demo):
        try:
            result = review.analyze(snap, stop, seed=7 if demo else None)
        except Exception as e:
            logging.warning("回顾分析 %s", type(e).__name__)
            result = False
        if not stop.is_set():
            self.ready.emit(n, result)

    @Slot(int, object)
    def submit(self, n, result):
        if self.ticket != n or not self.stop or self.stop.is_set():
            return
        self.stop = None
        try:
            note = review.commit(self.w.store, self.snap, result)
            self.status = (
                "已完成整理"
                if note
                else "没有新的独立证据"
                if result is not False
                else "分析失败，未写入"
            )
        except Exception as e:
            logging.warning("回顾提交 %s", type(e).__name__)
            self.status = "提交失败，未保存"
        self.show_status()
        if self.w.timeline.isVisible():
            self.w.timeline.refresh()
        self.w.update_panel()

    def shutdown(self):
        self.cancel()
        self.timer.stop()
        QApplication.instance().removeEventFilter(self)
