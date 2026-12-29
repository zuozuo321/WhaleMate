"""显式运行 --audio-check。只使用程序自己合成的音频，播放器始终静音。"""

import tempfile
import threading
import time
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from core.chat import Controller
from database.store import Store
from services.audio import Engine, defaults
from services.clients import rule_reply


def verify_audio(app):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        cfg = defaults()

        def engine():
            return Engine(
                cfg, Path(tempfile.mkdtemp(dir=base)), threading.Event(), lambda msg: None
            )

        try:
            e = engine()
            phrase = "今天的阳光很好，我们一起研究小车的轮子为什么转动。"
            ref = e.speak(phrase, "NEUTRAL")
            e.probe(ref)
            text, confidence, _, _ = engine().recognize(ref)
            if not text or confidence < -0.8:
                return 31
            s = Store(base / "qa.sqlite")
            try:
                c = Controller(s)
                job = c.prepare(s.chats()[0]["id"], text)
                reply = rule_reply(job)
                if not c.finish(job, reply, "离线规则") or s.turn != 1:
                    return 32
            finally:
                s.db.close()
            cfg.update(ref=str(ref), prompt=phrase)
            result = engine().speak(reply, job["state"]["current_mood"])
            player = QMediaPlayer()
            output = QAudioOutput()
            output.setMuted(True)
            output.setVolume(0)
            player.setAudioOutput(output)
            player.setSource(QUrl.fromLocalFile(str(result)))
            player.play()
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline and not player.position():
                app.processEvents()
                time.sleep(0.02)
            success = player.position() > 0 and player.duration() > 0
            player.stop()
            player.setSource(QUrl())
            return 0 if success else 33
        except Exception:
            return 34
