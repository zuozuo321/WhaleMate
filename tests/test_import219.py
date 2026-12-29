import sqlite3

import pytest

from core import memory
from core import wechat_import as wx
from core.chat import Controller
from database.store import Store


@pytest.mark.parametrize(
    "ext,text",
    [
        (".txt", "我：我喜欢海水\n大肥鱼：你好"),
        (".txt", "2024-01-01 09:00:00 我\n我喜欢海水\n大肥鱼 2024-01-02 09:30\n你好"),
        (".csv", "发送者,内容\n我,我喜欢海水\n大肥鱼,你好"),
        (".json", '[{"role":"我","content":"我喜欢海水"},{"role":"大肥鱼","content":"你好"}]'),
        (".jsonl", '{"sender":"我","text":"我喜欢海水"}\n{"sender":"大肥鱼","text":"你好"}'),
    ],
)
def test_formats(ext, text):
    data = wx.preview(wx.parse(text, ext), "我", "大肥鱼")
    assert [x[:2] for x in data] == [("user", "我喜欢海水"), ("assistant", "你好")]


def test_old(tmp_path):
    path = tmp_path / "旧库.sqlite3"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE turns(id INTEGER PRIMARY KEY,chat,role,body,stamp)")
    db.executemany(
        "INSERT INTO turns(chat,role,body,stamp) VALUES(?,?,?,?)",
        [
            ("甲", "user", "我叫小海", "2024-03-01"),
            ("乙", "user", "我喜欢蓝色", "2024-02-01"),
            ("甲", "assistant", "我叫小鱼", "2024-03-02"),
        ],
    )
    db.commit()
    db.close()
    before = path.read_bytes()
    assert len(wx.legacy(path)) == 2
    assert len(wx.legacy(path, "甲")) == 2
    assert before == path.read_bytes()


def test_import(tmp_path):
    path = tmp_path / "test.db"
    s = Store(path)
    with s.db:
        memory.manual(s, "基本信息", "我叫小海", 4, s.now())
    rows = wx.preview(
        wx.parse(
            "我：我叫阿云\n我：我喜欢咖啡\n我：我不喜欢咖啡了\n鱼：我喜欢苹果\n我：我正在学习编程\n我：验证码123456\n我：忘记咖啡\n甲：你好"
        ),
        "我",
        "鱼",
    )
    assert len(rows) == 5
    choices = {item["subject"] for _, item in wx.candidates(rows)}
    cid, n, m = wx.save(s, rows, choices)
    assert (n, m, s.turn) == (5, 2, 0)
    assert wx.save(s, rows, choices) == (None, 0, 0)
    assert not s.history(cid, context=True)
    assert len(s.live_facts()) == 3
    assert "阿云" not in str(s.live_facts()) and "苹果" not in str(s.live_facts())
    s.db.close()
    s = Store(path)
    assert wx.batches(s)[0]["n"] == 5
    job = Controller(s).prepare(cid, "我喜欢咖啡吗？")
    assert "不喜欢咖啡" in str(job["messages"])
    wx.undo(s, cid)
    assert len(s.history(cid)) == 1 and len(s.facts()) == 1
    assert not wx.batches(s)
    assert not s.rows("PRAGMA foreign_key_check")
    s.db.close()


def test_rollback(tmp_path, monkeypatch):
    s = Store(tmp_path / "store.db")
    rows = wx.preview(wx.parse("我：我喜欢海水"), "我", "鱼")

    def fail(*args):
        raise ValueError

    monkeypatch.setattr(memory, "put", fail)
    with pytest.raises(ValueError):
        wx.save(s, rows, {"偏好:海水"})
    assert len(s.chats()) == 1 and not wx.batches(s)
    s.db.close()


def test_recent_300(tmp_path):
    s = Store(tmp_path / "batch.db")
    rows = wx.preview(
        [
            wx.Row("user" if i % 2 == 0 else "assistant", "我喜欢海洋" if i % 2 == 0 else "好的")
            for i in range(300)
        ],
        "user",
        "assistant",
    )
    cid, n, m = wx.save(s, rows, {"偏好:海洋"})
    assert n == 300 and m == 1
    assert wx.save(s, rows, {"偏好:海洋"}) == (None, 0, 0)
    job = Controller(s).prepare(1, "我喜欢海洋吗？")
    assert "我喜欢海洋" in str(job["messages"][0])
    wx.undo(s, cid)
    assert not s.facts()
    assert not s.rows("PRAGMA foreign_key_check")
    s.db.close()


def test_disabled(tmp_path):
    s = Store(tmp_path / "disabled.db")
    s.save({"memory": False})
    rows = wx.preview(wx.parse("我：我喜欢橙子\n鱼：我叫阿鱼"), "我", "鱼")
    cid, n, m = wx.save(s, rows, {"偏好:橙子"})
    assert n == 2 and m == 0
    wx.undo(s, cid)
    assert not s.facts()
    s.db.close()
