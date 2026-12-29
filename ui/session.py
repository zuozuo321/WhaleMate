from PySide6.QtCore import Slot

from core.chat import Controller
from services.worker import Worker
from ui.common import info


class Session:
    def init_session(self):
        self.worker = Worker()
        self.worker.progress.connect(self.progress)
        self.worker.finished.connect(self.finished)
        self.controller = Controller(self.store)
        self.generation = 0
        self.job = None

    def busy(self):
        active = self.job is not None
        self.chat.send_btn.setVisible(not active)
        self.chat.stop.setVisible(active)
        self.chat.retry.setEnabled(not active and bool(self.last and self.last["reusable"]))
        self.chat.hits.setEnabled(bool(self.last))
        self.chat.note.setText("正在思考…" if active else "")
        online = self.store.cfg["online"] and not self.demo
        self.chat.status.setText(
            "●  " + (self.store.cfg["model"] if online else "离线规则 · 本地运行")
        )
        self.connection.setText(
            "●   "
            + ("课堂演示 · 离线" if self.demo else ("在线模式 · 待连接" if online else "离线模式"))
        )

    def send(self):
        if self.mobile.job:
            self.chat.note.setText("手机正在生成回复，请稍候")
            return
        if self.job or not self.chat.edit.toPlainText().strip():
            return
        if self.audio.mic or "asr" in self.audio.jobs:
            return
        text = self.audio.route(self.chat.edit.toPlainText().strip())
        if not text:
            self.chat.edit.clear()
            self.audio.clear_draft()
            return
        self.begin(text)

    def retry(self):
        if self.last and not self.job:
            self.begin(self.last["content"], self.last["id"])

    def begin(self, text, source=None):
        self.roam.cancel()
        try:
            job = self.controller.prepare(self.cid, text, retry_id=source)
        except ValueError as e:
            info(self, str(e))
            return
        self.audio.begin(job, self.audio.voice)
        if not source:
            self.audio.clear_draft()
            self.chat.edit.clear()
        self.generation += 1
        self.job = job
        self.refresh()
        self.pending = self.chat.append(
            dict(role="assistant", kind="正在思考", content="…", created=self.store.now())
        )
        self.handle = self.worker.start(self.generation, job, self.mode)

    @Slot(int, str)
    def progress(self, n, text):
        if self.job and n == self.generation:
            self.pending.setText(text)
            # 完成信号会 strip，流式阶段也要统一左边界，避免尾段偏移。
            self.audio.feed(text.lstrip())
            self.pending.fit(max(140, int(self.chat.area.viewport().width() * 0.69)))
            self.chat.note.setText("正在生成…")
            self.chat.origin.setText(
                self.store.cfg["name"]
                + "   ·   "
                + ("模型" if self.job["cfg"]["online"] else "离线规则")
            )

    @Slot(int, str, str)
    def finished(self, n, text, error):
        if not self.job or n != self.generation:
            return
        job, self.job = self.job, None
        online = job["cfg"]["online"]
        kind = "系统错误" if error else ("模型" if online else "离线规则")
        mid = self.controller.finish(job, error or text, kind)
        if mid and not error:
            with self.store.db:
                self.store.run(
                    "INSERT INTO voice_style VALUES(?,?)", mid, job["state"]["current_mood"]
                )
            self.audio.feed(text, mid)
            if self.audio.loop and not self.audio.reading:
                self.audio.record()
        else:
            self.audio.silence()
            self.audio.exit_loop()
        follow = self.chat.follow
        value = self.chat.bar.value()
        self.refresh()
        if not follow:
            from PySide6.QtCore import QTimer

            self.chat.follow = False
            QTimer.singleShot(40, lambda: self.chat.bar.setValue(value))
        if online:
            self.connection.setText("●   连接失败" if error else "●   已连接")

    def cancel(self):
        self.audio.reset()
        self.roam.cancel()
        if self.job:
            self.handle.set()
            self.generation += 1
            self.controller.finish(self.job, "已停止生成", "已停止")
            self.job = None
            self.refresh()

    def hits(self):
        from ui.timeline import references

        references(self)

    def closeEvent(self, event):
        self.mobile.shutdown()
        self.audio.guard.stop()
        from PySide6.QtWidgets import QApplication
        QApplication.instance().removeEventFilter(self.audio)
        self.roam.shutdown()
        self.timer.stop()
        if self.settings.running:
            self.settings.running.set()
        self.cancel()
        super().closeEvent(event)
