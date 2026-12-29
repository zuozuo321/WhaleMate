import pytest

from core import points
from core.chat import Controller
from core.strength import DAY
from database import archive
from services.clients import rule_reply

START = 1704067200
FIRST = "左边两个轮子一动就停不下来，我今天快被这车整崩溃了。"
NEXT = "昨天那两个轮子终于能停了！"
WHERE = "你还记得我最开始说的是哪边的轮子吗？"


def say(s, text):
    c = Controller(s)
    j = c.prepare(1, text)
    reply = rule_reply(j)
    c.finish(j, reply, "离线规则")
    return j, reply


def pair(s):
    job, _ = say(s, FIRST)
    assert job["state"]["current_mood"] == "CARING"
    p = points.get(s, 1)
    s.advance(1)
    job, reply = say(s, NEXT)
    assert "轮子" in reply and "作用" in reply
    assert points.get(s, 1)["strength"] > p["strength"]
    assert points.get(s, 2)["chain"] == 1


def test_journey(s):
    pair(s)
    s.advance(3)
    assert "还是" in say(s, "车又出问题了。")[1]
    job, answer = say(s, "那定积分怎么做？")
    assert "原函数" in answer and "车" not in answer and not job["facts"]
    assert "左边" in say(s, WHERE)[1] and not s.archive_reads
    s.advance(120)
    assert "左边" in s.archive.read_text(encoding="utf8")
    assert not say(s, "今天有点累")[0]["facts"] and not s.archive_reads
    assert "左边" in say(s, WHERE)[1] and s.archive_reads == 1
    assert "右边" in say(s, "我那天说反了，是右边。")[1]
    assert "右边" in say(s, "现在轮子是哪边？")[1]
    answer = say(s, WHERE)[1]
    assert "右边" in answer and "左边" in answer
    say(s, "忘掉这件事")
    archive.sync(s, True)
    s.export(s.path.parent / "out")
    for path in [s.archive, s.path.parent / "out"]:
        assert "左边" not in path.read_text(encoding="utf8")
    assert not say(s, WHERE)[0]["facts"]


def test_archive_guards(s, monkeypatch):
    say(s, FIRST)
    s.advance(150)
    s.archive.write_bytes(b"broken")
    assert "左边" in say(s, WHERE)[1]
    s.archive.unlink()
    assert "左边" in say(s, WHERE)[1]
    monkeypatch.setattr(archive, "write_file", lambda *a: (_ for _ in ()).throw(OSError()))
    s.archive.unlink()
    assert not say(s, WHERE)[0]["facts"]
    assert s.archive_error


def test_question_not_proof(s):
    say(s, "我今天参加了比赛")
    assert not say(s, "你还记得我拿了一等奖吗？")[0]["facts"]
    assert not any("一等奖" in p["summary"] for p in s.rows("SELECT * FROM points"))
    n = s.archive_reads
    say(s, "帮我记得明天交作业")
    assert s.archive_reads == n


def test_turn_and_retry(s):
    c = Controller(s)
    j = c.prepare(1, FIRST)
    c.finish(j, "x", "已停止")
    retry = c.prepare(1, FIRST, retry_id=j["source"])
    c.finish(j, "late", "模型")
    c.finish(retry, "y", "离线规则")
    c.finish(retry, "z", "模型")
    assert s.history(1)[-1]["content"] == "y"
    assert s.turn == len(s.events(0)) == len(s.rows("SELECT * FROM points")) == 1


def test_association(s):
    with s.db:
        pid = points.create(s, "经历", "甲", "题", [], START, "a")
        s.run("UPDATE points SET strength=67 WHERE id=?", pid)
        for i in range(3):
            now = START + (i == 2) * DAY
            s.run("UPDATE space SET turn=turn+1")
            assert points.settle(s, pid, str(i), "关联", 8, now) == pytest.approx(8)
            assert not points.settle(s, pid, str(i), "关联", 8, now)
        assert points.get(s, pid)["layer"] == "永久"
    points.action(s, pid, "取消永久")
    assert points.get(s, pid)["layer"] == "活跃"


def test_fragments(s):
    say(s, "我最近在准备答辩")
    say(s, "我试了几次程序")
    say(s, "然后我又改了几次")
    s.advance(1)
    p = s.rows("SELECT * FROM points WHERE kind='经历'")[0]
    assert "改了" in p["summary"] and len(points.ids(s, p["id"])) == 2


def test_pin_and_budget(s):
    with s.db:
        for i in range(12):
            pid = points.create(
                s, "事实", str(i) + "喜欢酸奶" * 8, "主题" + str(i), [], START, str(i)
            )
            s.run("UPDATE points SET lock='置顶',layer='永久' WHERE id=?", pid)
    s.cfg["resident_budget"] = 100
    j, _ = say(s, "定积分怎么做？")
    assert j["pack"]["compressed"] and len(j["pack"]["resident"]) <= 100
    assert j["messages"][-1]["content"] == "定积分怎么做？"
    s.save({"memory": False})
    j, _ = say(s, "你记得以前我说过的酸奶吗？")
    assert not j["pack"] and not s.archive_reads
