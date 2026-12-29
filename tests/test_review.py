import sqlite3
from threading import Event

import pytest
from test_story import FIRST, START, WHERE, pair, say

from core import emotion, points, review
from core.strength import DAY, losses
from database.schema import MIGRATIONS
from database.store import Store


def plan(s):
    snap = review.snapshot(s)
    return snap, review.analyze(snap, seed=24)


def test_one_hundred(s):
    pair(s)
    before = emotion.current(s, s.now())
    assert review.commit(s, *plan(s))
    counts = [dict(r) for r in s.run("SELECT * FROM points")]
    assert {p["kind"] for p in counts} == {"经历", "概括", "假设"}
    assert s.turn == 2
    after = emotion.current(s, s.now())
    assert 0 < after["mood_value"] - before["mood_value"] <= 2
    assert (before["familiarity"], before["interaction_count"]) == (
        after["familiarity"],
        after["interaction_count"],
    )
    for _ in range(100):
        assert not review.commit(s, *plan(s))
    assert counts == s.rows("SELECT * FROM points")
    assert len(s.rows("SELECT * FROM reviews")) == 1 and len(s.history(1)) == 4
    with pytest.raises(ValueError):
        points.action(s, 4, "置顶")
    assert "可能" not in str(say(s, WHERE)[0]["messages"])
    points.action(s, 4, "确认")
    assert points.get(s, 4)["kind"] == "事实"
    points.action(s, 1, "删除")
    assert not points.get(s, 4) and not points.get(s, 3)
    assert not s.rows("SELECT * FROM reviews")


@pytest.mark.parametrize("change", ["delete", "off", "input", "edit", "space", "cancel"])
def test_stale(s, change, tmp_path):
    pair(s)
    snap, result = plan(s)
    if change == "delete":
        points.action(s, 1, "删除")
    if change == "off":
        s.save({"memory": False})
    if change == "input":
        say(s, "你好")
    if change == "edit":
        points.action(s, 1, "编辑", "更新后的经历")
    if change == "space":
        alt = Store(tmp_path / "another")
        assert not review.commit(alt, snap, result)
        alt.db.close()
        return
    if change == "cancel":
        e = Event()
        e.set()
        result = review.analyze(snap, e)
    assert not review.commit(s, snap, result)
    assert not s.rows("SELECT * FROM reviews")


def test_rollback(s, monkeypatch):
    pair(s)
    snap, result = plan(s)

    def fail(*args):
        raise ValueError

    monkeypatch.setattr(review, "feedback", fail)
    with pytest.raises(ValueError):
        review.commit(s, snap, result)
    assert len(s.rows("SELECT * FROM points")) == 2
    assert not s.rows("SELECT * FROM reviews")


def test_limits(s):
    pair(s)
    s.save({"auto_review": True})
    for i in range(3):
        assert review.snapshot(s, True)
        assert not review.snapshot(s, True)
        s.advance(0.025)
    assert not review.snapshot(s, True)
    with s.db:
        for i in range(5):
            review.feedback(s, str(i), [1], s.now(), 3)
    assert s.run("SELECT sum(abs(delta)) FROM mood_feedback").fetchone()[0] == 4
    s.advance(1)
    assert review.snapshot(s, True)


def test_restart(tmp_path):
    path = tmp_path / "restart"
    s = Store(path, clock=lambda: START, mode="demo")
    pair(s)
    review.commit(s, *plan(s))
    say(s, WHERE)
    say(s, "我之前说反了，是右边")
    assert not s.rows("SELECT * FROM reviews")
    say(s, "忘掉这件事")
    s.db.close()
    s = Store(path, clock=lambda: START + DAY, mode="demo")
    assert not say(s, WHERE)[0]["facts"]
    assert not review.commit(s, *plan(s))
    assert "左边" not in str(s.history(1, context=True))
    s.db.close()


def test_v1_upgrade(tmp_path):
    path = tmp_path / "old"
    db = sqlite3.connect(path)
    db.executescript(
        "".join(MIGRATIONS[:2])
        + """PRAGMA user_version=2;
        INSERT INTO conversations VALUES(1,'demo',1);
        INSERT INTO messages(cid,role,content,created,kind) VALUES(1,'user','我喜欢咖啡',1,'用户');
        INSERT INTO memories(category,subject,content,importance,created_at,updated_at,status,origin,source_message_id)
        VALUES('喜欢','偏好:咖啡','我喜欢咖啡',4,1,1,'有效','用户消息',1);
        INSERT INTO memories(category,subject,content,importance,created_at,updated_at,status,origin)
        VALUES('喜欢','偏好:猫','我喜欢猫',4,1,1,'有效','用户消息');
    """
    )
    db.close()
    s = Store(path, clock=lambda: 1)
    assert points.get(s, 1)["layer"] == "活跃"
    assert points.get(s, 1)["snapshot"] == "{}" and points.ids(s, 1) == [1]
    assert points.get(s, 2)["trust"] == "待确认"
    assert len(s.live_facts()) == 1
    s.delete(1)
    assert not s.live_facts() and len(s.facts()) == 2
    s.db.close()


def test_restore(s, tmp_path):
    pair(s)
    s.advance(150)
    backup = tmp_path / "separate" / "copy"
    backup.parent.mkdir()
    s.backup(backup)
    db = Store(backup, clock=lambda: START, mode="demo")
    assert db.archive.exists()
    assert "左边" in say(db, WHERE)[1]
    db.db.close()


def test_clock(s):
    say(s, FIRST)
    s.advance(15, 200)
    p = points.get(s, 1)
    before = losses(p, s.now(), s.turn, s.cfg)
    s.clock = lambda: START - 30 * DAY
    with s.db:
        s.maintain()
    assert losses(p, s.now(), s.turn, s.cfg) == before


def test_background(s):
    say(s, "我特别开心！")
    say(s, "我特别开心！")
    events = s.events(0)
    assert events[0][2]["background"]["value"] == 0 and events[1][2]["background"]["value"] > 0
    assert len(s.rows("SELECT * FROM points")) == 1


def test_recognition(s):
    say(s, FIRST)
    say(s, WHERE)
    after = points.get(s, 1)
    say(s, WHERE)
    assert points.get(s, 1)["strength"] == after["strength"]
    assert len(s.rows("SELECT * FROM changes WHERE reason='主动回忆'")) == 1
