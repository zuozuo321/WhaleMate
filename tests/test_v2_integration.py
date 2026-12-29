import json
import time
from threading import Event

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_story import FIRST, START, WHERE, pair, say

from app.demo import seed
from core import points, review
from database.store import Store
from ui.main_window import Window


def test_demo_acceptance(s):
    seed(s)
    initial = [r["summary"] for r in archive_rows(s)]
    assert len(s.events(0)) == 20
    snap = review.snapshot(s)
    result = review.analyze(snap, seed=7)
    assert result and review.commit(s, snap, result)
    assert s.rows("SELECT 1 FROM points WHERE kind='假设'")
    s.advance(60)
    s.advance(turns=100)
    assert not s.archive_reads
    from core.chat import Controller
    from services.clients import rule_reply

    c = Controller(s)
    job = c.prepare(s.chats()[0]["id"], "还记得当初打滑的是哪侧车轮吗？")
    assert "左侧" in rule_reply(job)
    assert job["facts"][0]["kind"] == "经历"
    assert not s.rows("SELECT 1 FROM points WHERE kind IN ('概括','假设')")
    assert s.archive_reads == 1
    seed(s, True)
    assert not s.rows("SELECT * FROM reviews")
    assert s.turn == 20 and s.state["shift"] == 0
    assert [r["summary"] for r in archive_rows(s)] == initial


def archive_rows(s):
    return [json.loads(r) for r in s.archive.read_text(encoding="utf8").splitlines()]


def test_review_changes_and_retract(s):
    with s.db:
        for word in ("键盘按键故障", "键盘按键修好了", "键盘按键恢复正常"):
            msg = s.add(1, "user", word, "用户", START)
            points.create(
                s,
                "经历",
                word,
                "设备",
                [msg],
                START,
                str(msg),
                phase="遇阻" if msg == 1 else "进展",
            )
    snap = review.snapshot(s)
    result = review.analyze(snap, seed=4)
    review.commit(s, snap, result)
    assert points.get(s, 1)["strength"] == 29
    points.action(s, 2, "删除")
    assert points.get(s, 1)["strength"] == 27.5
    assert not s.rows("SELECT 1 FROM points WHERE kind='概括'")


def test_sticky_and_restore(s):
    say(s, FIRST)
    points.action(s, 1, "置顶")
    s.advance(360)
    assert points.get(s, 1)["layer"] == "永久"
    assert "轮子" in say(s, "简单讲讲积分")[0]["pack"]["resident"]
    points.action(s, 1, "取消永久")
    assert points.get(s, 1)["layer"] == "归档"
    points.action(s, 1, "恢复")
    assert points.get(s, 1)["layer"] == "活跃"
    assert not s.archive.read_bytes()


def test_offline_no_request(s, monkeypatch):
    import socket

    def error(*a):
        pytest.fail("network access")

    monkeypatch.setattr(socket.socket, "connect", error)
    pair(s)
    snap = review.snapshot(s)
    assert review.commit(s, snap, review.analyze(snap))
    assert say(s, "你还记得上次轮子的问题吗？")[1]


def test_manual_does_not_reanimate(s):
    say(s, FIRST)
    s.advance(150)
    say(s, WHERE)
    assert "左边" not in str(say(s, "新话题")[0]["messages"])
    points.action(s, 1, "删除")
    assert not s.archive.read_bytes()
    assert "左边" not in str(s.rows("SELECT * FROM turns"))


def test_persist_pending(tmp_path):
    path = tmp_path / "x"
    s = Store(path, clock=lambda: START)
    say(s, "我试了键盘的开关")
    say(s, "然后改了接线")
    assert s.rows("SELECT 1 FROM fragments")
    s.db.close()
    s = Store(path, clock=lambda: START + 901)
    with s.db:
        s.maintain()
    assert len(points.ids(s, 1)) == 2
    assert not s.rows("SELECT 1 FROM fragments")
    s.db.close()


def test_v2_style(s):
    say(s, "我喜欢先举例")
    assert "先举个例子" in say(s, "定积分怎么做？")[1]


def test_consent(s):
    s.mode = "personal"
    with pytest.raises(ValueError):
        s.advance(30)


def test_advanced_interactions(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    db = Store(tmp_path / "temp", mode="demo")
    w = Window(db, "demo")
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    w.go(1)
    w.resize(870, 610)
    QTest.qWait(60)
    try:
        original = review.analyze

        def delayed(*args, **kwargs):
            time.sleep(0.12)
            return original(*args, **kwargs)

        monkeypatch.setattr(review, "analyze", delayed)
        w.roam.start()
        assert w.roam.stop
        w.chat.edit.setPlainText("测试取消")
        for _ in range(20):
            time.sleep(0.012)
            app.processEvents()
        assert not db.rows("SELECT * FROM reviews")
        w.roam.start()
        for _ in range(60):
            time.sleep(0.012)
            app.processEvents()
            if w.roam.stop is None:
                break
        assert len(db.rows("SELECT * FROM reviews")) == 1
        w.timeline.tabs.setCurrentIndex(2)
        assert w.timeline.logs.count() == 1
        w.timeline.tabs.setCurrentIndex(0)
        w.timeline.advance(60, 100)
        w.timeline.filter.setCurrentText("归档")
        assert w.timeline.items.count()
        w.timeline.tabs.setCurrentIndex(1)
        assert w.memory.rows
        w.go(2)
        w.go(3)
        w.go(0)
    finally:
        w.close()
        db.db.close()


@pytest.mark.parametrize("fault", ["timeout", "bad_format"])
def test_service_fault(s, monkeypatch, fault):
    from core.chat import Controller
    from services import clients
    from services.worker import Worker

    def broken(*args):
        if fault == "timeout":
            raise clients.ServiceError("请求超时")
        yield {"bad": "mock"}

    monkeypatch.setattr(clients, "online", broken)
    s.cfg["online"] = True
    c = Controller(s)
    j = c.prepare(1, "今天我去学校")
    worker = Worker()
    out = []
    worker.finished.connect(lambda n, text, err: out.append(err))
    worker.run(1, j, "dev", "mock", Event())
    assert out[0]
    c.finish(j, out[0], "系统错误")
    s.cfg["online"] = False
    assert say(s, "你好")[1] and s.turn == 2
