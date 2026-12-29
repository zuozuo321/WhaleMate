"""手动执行 python -m scripts.online_song_verify 时联网，临时库全程静音。"""

import tempfile, time
from pathlib import Path

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from ui.main_window import Window
from database.store import Store

app = QApplication([])
with tempfile.TemporaryDirectory() as tmp:
    s = Store(Path(tmp) / "temp.sqlite")
    w = Window(s, "dev")
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    a = w.audio
    a.output.setMuted(True)
    a.output.setVolume(0)
    w.chat.edit.setPlainText("大肥鱼，帮我唱一段《Emptyverse》")
    w.send()
    t = time.monotonic()
    prev = ""
    passed = False
    while time.monotonic() - t < 260:
        app.processEvents()
        time.sleep(0.025)
        msg = w.chat.sound.text()
        passed = passed or "Seed-VC 推理通过" in msg or "Seed-VC 推理通过" in a.passed
        if msg != prev:
            print(round(time.monotonic() - t, 2), msg, flush=True)
            prev = msg
        if a.channel == "song" and a.player.position() > 250:
            break
        if not a.jobs and not a.channel:
            break
    print(
        w.tabs.currentIndex(),
        a.channel,
        a.player.position(),
        s.turn,
        len(w.music.rows()),
        flush=True,
    )
    ok = (
        a.channel == "song"
        and a.player.position() > 200
        and s.turn == 0
        and w.tabs.currentIndex() == 0
    )
    w.close()
    s.db.close()
    assert ok and passed
