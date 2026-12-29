"""用临时数据库实拍课堂演示。--voice 需要本机 V5，既不读日常数据，也不向外发送内容。"""

import json
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.paths import ROOT
from database.store import Store
from ui.main_window import Window


def wait_for(done, timeout=12):
    start = monotonic()
    while not done():
        if monotonic() - start > timeout:
            raise TimeoutError("演示任务超时")
        QTest.qWait(30)


def capture(dest: Path, voice=False, width=1280, height=820):
    dest.mkdir(exist_ok=True, parents=True)
    app = QApplication([])
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setStyleSheet((ROOT / "ui/theme.qss").read_text(encoding="utf8"))
    app.setQuitOnLastWindowClosed(False)
    with TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "class.sqlite", mode="demo")
        w = Window(store, "demo")
        w.audio.output.setMuted(True)
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.resize(width, height)
        w.show()

        def save(name, widget=w):
            QTest.qWait(210)
            # 声音设置下方会列出运行目录，只拍摄音色控制卡片。
            if widget is w and w.tabs.currentIndex() == 5:
                widget = w.studio.workshop.wave.parentWidget()
            pic = widget.grab()
            print(name, pic.width(), pic.height(), flush=True)
            assert pic.save(str(dest / (name + ".png")))
            pic.scaledToWidth(900, Qt.SmoothTransformation).save(str(dest / (name + "-small.png")))

        try:
            # 直接通过窗口切页。演示脚本不依赖导览文案，也不代发聊天消息。
            w.create()
            save("opening")
            w.lookup.setText("摄影")
            w.refresh_list()
            assert w.list.count()
            save("find")
            w.lookup.clear()
            w.refresh_list()
            w.go(1)
            save("timeline")
            w.timeline.tabs.setCurrentIndex(1)
            save("facts")
            w.timeline.tabs.setCurrentIndex(0)
            w.go(2)
            w.emotion.period.setCurrentIndex(1)
            save("emotion")
            w.go(4)
            save("music")
            w.go(5)
            w.studio.engine.setCurrentIndex(2)
            lab = w.studio.workshop
            lab.text.setText("这里是大肥鱼的声音工坊。")
            if voice:
                lab.preview(True)
                wait_for(lambda: "lab" not in w.audio.jobs, 240)
                assert len(lab.takes) == 3, lab.note.text()
                details = []
                for i, sound in enumerate(lab.takes):
                    lab.play(i)
                    save("take" + "ABC"[i])
                    p = dest / f"take{'ABC'[i]}.wav"
                    p.write_bytes(sound.path.read_bytes())
                    details.append({"file": p.name, "seconds": sound.seconds, "scale": sound.scale})
                assert sorted(t.scale for t in lab.takes) == [70, 100, 115]
                (dest / "takes.json").write_text(json.dumps(details, indent=2), "utf8")
                lab.select_take()
                assert lab.lora.value() == lab.takes[2].scale
            save("studio")
            w.go(0)
            for page_id, name in [(0, "chat"), (1, "memory"), (2, "mood"), (5, "lab")]:
                w.resize(828, 592)
                w.go(page_id)
                save("narrow-" + name)
            assert not store.rows("PRAGMA foreign_key_check")
        finally:
            w.close()
            w.deleteLater()
            app.sendPostedEvents(None, QEvent.DeferredDelete)
            app.processEvents()
            store.db.close()
            if voice:
                from services.audio import WORKERS

                WORKERS["tts"].close()


if __name__ == "__main__":
    ap = ArgumentParser()
    ap.add_argument("--voice", action="store_true", help="真实运行本地 V5 三档盲听")
    ap.add_argument("--out", type=Path, default=ROOT / "build/qa230/ui")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=820)
    args = ap.parse_args()
    capture(args.out, args.voice, args.width, args.height)
