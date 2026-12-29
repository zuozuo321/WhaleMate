import sqlite3
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.demo import seed
from app.paths import ROOT
from core import memory
from core.chat import Controller
from database.schema import MIGRATIONS
from database.store import Store
from ui.main_window import Window


def test_backup(tmp_path):
    path = tmp_path / "s"
    s = Store(path)
    c = Controller(s)
    job = c.prepare(1, "我喜欢咖啡")
    c.finish(job, "好的", "离线规则")
    s.save(dict(top_k=7, api_key="never-store-this"))
    s.backup(tmp_path / "b")
    s.export(tmp_path / "out")
    assert "never-store-this" not in (tmp_path / "out").read_text(encoding="utf8")
    s.db.close()
    for f in (path, tmp_path / "b"):
        s = Store(f)
        assert s.cfg["top_k"] == 7 and len(s.history(1)) == 2
        assert not s.rows("PRAGMA foreign_key_check")
        s.delete(1)
        assert s.facts()[0]["source_message_id"] is None
        assert not s.rows("PRAGMA foreign_key_check")
        s.db.close()


def test_migration(tmp_path):
    path = tmp_path / "old"
    db = sqlite3.connect(path)
    db.executescript(
        MIGRATIONS[0] + "PRAGMA user_version=1; INSERT INTO conversations VALUES(1,'旧标题',0);"
    )
    db.close()
    s = Store(path)
    assert s.chats()[0]["title"] == "旧标题" and s.history(1) == []
    s.db.close()


def test_corrupt(tmp_path):
    path = tmp_path / "bad"
    path.write_bytes(b"not a valid database" * 30)
    with pytest.raises(sqlite3.DatabaseError):
        Store(path)


def test_demo(tmp_path):
    s = Store(tmp_path / "demo")
    seed(s)
    s.create()
    seed(s)
    assert len(s.chats()) == 8
    seed(s, True)
    assert len(s.chats()) == 7 and len(s.events(0)) == 20
    assert len([r for r in s.facts() if r["status"] == "已替代"]) == 1
    s.db.close()


def test_manual(tmp_path):
    s = Store(tmp_path / "db")
    n = memory.manual(s, "喜欢", "我喜欢牛奶", 3, 1)
    memory.manual(s, "喜欢", "我喜欢牛奶", 5, 2, n)
    assert s.facts()[0]["importance"] == 5
    memory.manual(s, "不喜欢", "我不喜欢牛奶了", 4, 3)
    with s.db:
        memory.confirm_fact(s, s.facts()[-1], 4)
    assert s.facts()[0]["category"] == "喜欢"
    s.db.close()


@pytest.fixture
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet((ROOT / "ui/theme.qss").read_text(encoding="utf8"))
    s = Store(tmp_path / "temp")
    w = Window(s, "dev")
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    QTest.qWait(100)
    yield w
    w.close()
    w.deleteLater()
    from PySide6.QtCore import QEvent
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()
    s.db.close()


def wait_for_idle(w):
    for _ in range(250):
        QApplication.processEvents()
        time.sleep(0.02)
        if w.job is None:
            return
    raise AssertionError(w.chat.note.text())


def test_send_retry_cancel(window):
    w = window
    w.chat.edit.setPlainText("我喜欢牛奶")
    QTest.keyClick(w.chat.edit, Qt.Key_Return)
    w.send()
    wait_for_idle(w)
    assert w.job is None and len(w.store.history(1)) == 2
    assert w.store.history(1)[-1]["kind"] == "离线规则"
    w.retry()
    w.cancel()
    assert len(w.store.events(0)) == 1 and len(w.store.facts()) == 1
    assert w.store.history(1)[-1]["kind"] == "已停止"
    w.chat.edit.setPlainText("你好")
    w.send()
    n = w.generation
    w.create()
    w.finished(n, "过期的结果", "")
    assert not w.store.history(w.cid)
    assert len(w.store.history(1)) == 4


def test_layout(window):
    w = window
    for width, height in [(1280, 820), (880, 620)]:
        w.resize(width, height)
        for i in [1, 2, 3, 0]:
            w.go(i)
            QTest.qWait(40)
            assert w.tabs.currentIndex() == i
    assert not w.chat.side.isVisible()
    w.chat.edit.setPlainText("中文测试" * 200 + "longword" * 120)
    w.send()
    QTest.qWait(150)
    assert w.chat.bubbles[0].height() > 400
    w.chat.bar.setValue(0)
    wait_for_idle(w)
    assert w.chat.bar.value() < 60
    QTest.keyClick(w.chat.edit, Qt.Key_Return, Qt.ShiftModifier)
    assert "\n" in w.chat.edit.toPlainText()


def test_settings(window, monkeypatch):
    w = window
    monkeypatch.setattr("ui.settings.info", lambda *_: None)
    w.go(3)
    w.settings.fields["name"].setText("小蓝鲸")
    w.settings.save()
    w.go(0)
    assert w.store.cfg["name"] == "小蓝鲸"
    assert w.tabs.currentWidget() == w.chat


def test_isolate_after_forget_command(tmp_path):
    s = Store(tmp_path / "demo")
    c = Controller(s)
    c.prepare(1, "我喜欢牛奶")
    job = c.prepare(1, "不要记住牛奶")
    c.finish(job, "牛奶", "离线规则")
    assert len(s.facts()) == 1
    assert not s.history(1, context=True)
    s.db.close()


def test_bad_input_and_history(tmp_path):
    s = Store(tmp_path / "normal")
    s.cfg["context"] = 2
    c = Controller(s)
    for msg in (" ", "验证码 123456", "x" * 4001):
        with pytest.raises(ValueError):
            c.prepare(1, msg)
    assert not s.history(1)
    for t in ("早上好", "昨天我跑步", "继续"):
        job = c.prepare(1, t)
        c.finish(job, "测试", "离线规则")
    assert len(job["messages"]) == 4
    assert job["previous"] == "昨天我跑步"
    s.db.close()


def test_voice_controls_local(window):
    w = window
    for t, mode in [("今天先别用语音了", 0), ("恢复语音", 3)]:
        w.chat.edit.setPlainText(t)
        w.send()
        assert not w.job and w.audio.cfg["mode"] == mode
    assert w.store.turn == 0
    assert w.audio.route("别唱了，继续讲 PID") == "继续讲 PID"
    w.audio.dispatch("speech", "obsolete", (True, None))
    assert not w.audio.channel


def test_voice_draft(window):
    w = window
    path = w.audio.base / "job-synthetic"
    path.mkdir()
    w.audio.transcribed(("我喜歡 Tim8", -0.2, path / "empty.wav", False))
    assert "TIM8" in w.chat.edit.toPlainText() and w.store.turn == 0
    w.audio.discard()
    assert not path.exists() and not w.store.turn
    path.mkdir()
    w.audio.transcribed(("我喜歡牛奶", -0.2, path / "empty.wav", False))
    w.chat.edit.setPlainText("我喜欢草莓")
    w.send()
    wait_for_idle(w)
    assert w.store.turn == 1 and w.store.history(1)[0]["content"] == "我喜欢草莓"
    assert not path.exists()
    assert len(w.store.rows("SELECT * FROM voice_style")) == 1


def test_media_ui(window):
    w = window
    for size in ((880, 620), (1280, 820)):
        w.resize(*size)
        for i in (4, 5, 0):
            w.go(i)
            QTest.qWait(50)
            assert w.tabs.currentIndex() == i
    assert not w.audio.busy()


def test_music_session(window):
    import json

    w = window
    song = dict(title="测试", start=0, end=25, duration=80)
    with w.store.db:
        w.store.run("INSERT INTO songs VALUES(?,?)", 1, json.dumps(song))
    w.music.current = dict(song, id=1)
    w.music.bounds = (22, 47)
    w.music.position = 4250
    w.music.remember()
    w.music.reset()
    w.music.restore()
    assert tuple(w.music.bounds) == (22, 47) and w.music.position == 4250
    w.create()
    assert not w.music.current
    w.select(1)
    assert w.music.current["id"] == 1


def test_invalidation(window):
    w = window
    w.chat.edit.setPlainText("我喜欢苹果")
    w.send()
    wait_for_idle(w)
    w.audio.reading = (w.store.history(1)[-1]["id"], w.store.state["revision"], "HAPPY")
    with w.store.db:
        memory.forget(w.store)
    w.audio.guard_media()
    assert not w.audio.reading


def test_catalog_cache_and_controls(window):
    from services.catalog import item, SOURCES

    c = window.music.catalog
    c.cache[SOURCES[0]] = dict(
        q="", rows=[item(SOURCES[0], "普通", "", "a"), item(SOURCES[0], "清唱", "", "b")]
    )
    c.render()
    assert c.results[0]["dry"] and not c.get.isEnabled()
    c.only.setChecked(True)
    assert len(c.results) == 1
    c.subscribe(True)
    assert c.cfg["auto"] and window.store.turn == 0
    c.clear()
    assert not c.results and not window.store.turn


def test_catalog_unique(window):
    c = window.music.catalog
    row = dict(
        title="示例",
        src="qa.wav",
        sha256="sample",
        version="",
        alias="",
        type="干声",
        tags="",
        duration=5,
        start=0,
        end=5,
        cs=0,
        ce=0,
        shift=0,
        steps=20,
        level=100,
    )
    c.add([row, row])
    c.add([dict(row, src="other.wav")])
    assert len(window.music.rows()) == 1
    assert window.store.turn == 0


def test_chat_song_offline(window):
    w = window
    w.audio.cfg["online_songs"] = False
    w.chat.edit.setPlainText("唱一首《陌生歌曲》")
    w.send()
    assert w.tabs.currentIndex() == 0 and not w.audio.jobs and w.store.turn == 0
    assert "本地" in w.chat.sound.text()


def test_chat_song_cancel(window, monkeypatch):
    w = window

    def worker(e, title):
        e.stop.wait(1)
        return None, "旧结果", []

    monkeypatch.setattr("services.request_song.resolve", worker)
    w.chat.edit.setPlainText("帮我唱一段《雨天》")
    w.send()
    assert "song" in w.audio.jobs
    w.create()
    QApplication.processEvents()
    assert "旧结果" not in w.chat.sound.text() and not w.audio.jobs and w.store.turn == 0


def test_legacy_style(window):
    w = window
    w.audio.cfg["target"] = "demo.wav"
    w.music.select_style()
    assert w.music.legacy() and w.music.gain.value() == 38
    assert w.music.fields["steps"].value() == 50
    w.music.style.setCurrentIndex(1)
    assert not w.music.legacy() and w.music.gain.value() == 55
    assert w.music.fields["steps"].isEnabled()

def test_import_dialog(window, monkeypatch, tmp_path):
    from ui import import_dialog as ui
    w = window
    w.go(1)
    d = ui.ImportDialog(w.memory)
    d.setAttribute(Qt.WA_DontShowOnScreen)
    d.show()
    d.populate(ui.wx.parse("我：我喜欢游泳\n大肥鱼：我喜欢看书\n我：我在学绘画"))
    QTest.qWait(50)
    assert len(d.chosen()) == 2 and d.submit.isEnabled()
    d.check(False)
    assert not d.chosen()
    d.check(True)
    d.populate(ui.wx.parse("我：我喜欢游泳\n大肥鱼：我喜欢看书\n我：我在学绘画"))
    monkeypatch.setattr(ui,"confirm",lambda *args: True)
    monkeypatch.setattr(ui,"info",lambda *args: None)
    d.apply()
    cid = ui.wx.batches(w.store)[0]["cid"]
    w.select(cid)
    assert len(w.store.history(cid)) == 3 and len(w.store.live_facts()) == 2
    w.go(1)
    d = ui.ImportDialog(w.memory)
    monkeypatch.setattr(ui.QInputDialog,"getItem",lambda *args: (args[3][0],True))
    d.undo()
    assert not ui.wx.batches(w.store) and not w.store.facts()
    assert w.cid != cid

def test_voice_workshop(window):
    import json
    from services.tone import PRESETS
    panel = window.studio.workshop
    panel.presets.setCurrentText("轻柔夜话")
    assert panel.values() == list(PRESETS["轻柔夜话"])
    panel.controls[0].setValue(3)
    panel.name.setText("课间")
    panel.store()
    panel.presets.setCurrentText("原始合成")
    assert panel.values() == [0]*6
    panel.presets.setCurrentText("课间")
    panel.apply()
    cfg = json.loads(window.audio.s.rows("SELECT body FROM audio_settings")[0]["body"])
    assert cfg["tones"]["课间"] == cfg["tone"] == panel.values()
    assert cfg["tone"][0] == 3

def test_stable_voice_controls(window):
    import json
    panel = window.studio.workshop
    assert not panel.expression.isChecked()
    for enabled in (True, False):
        panel.expression.setChecked(enabled)
        saved = json.loads(window.audio.s.rows("SELECT body FROM audio_settings")[0]["body"])
        assert saved["expressive"] is enabled

def test_voice_match_switch(window):
    import json
    panel = window.studio.workshop
    assert panel.match.isChecked()
    for enabled in (False, True):
        panel.match.setChecked(enabled)
        saved = json.loads(window.audio.s.rows("SELECT body FROM audio_settings")[0]["body"])
        assert saved["match_voice"] is enabled

def test_v5_switch(window, tmp_path):
    from services.audio import Engine
    from types import SimpleNamespace
    studio = window.studio
    (tmp_path / "ref.wav").touch()
    studio.fields["gsv_dir"].setText(str(tmp_path))
    studio.engine.setCurrentIndex(2)
    studio.save()
    cfg = window.audio.cfg
    assert cfg["gsv"] and not cfg["fast_voice"]
    ref, script = Engine.voice_reference(SimpleNamespace(cfg=cfg))
    assert ref == str(tmp_path / "ref.wav") and "魔搭" in script
    studio.engine.setCurrentIndex(0)
    studio.save()
    assert not cfg["gsv"] and not cfg["fast_voice"]
