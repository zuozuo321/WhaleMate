import pytest
from core.chat import Controller
from core.sound import command, song_question
from database.store import Store
from services.clients import rule_reply


@pytest.mark.parametrize("question", [
    "你刚才唱了什么歌？", "你唱的是哪首", "刚刚唱的歌叫什么", "唱完了吗",
    "你知道自己唱歌了吗", "你刚才唱的是《雨爱》吗？",
])
def test_question_not_new_request(question):
    assert song_question(question)
    assert not command(question)[0]


def test_voice_and_song_commands():
    assert command("用语音回复我")[0] == "voice"
    assert command("帮我唱一段《雨爱》")[0] == "make"
    assert command("你唱完了吗")[0] == ""


def test_song_history(tmp_path):
    path = tmp_path / "test.sqlite"
    s = Store(path)
    cid = s.chats()[0]["id"]
    with s.db:
        s.add(cid, "assistant", "我开始唱了《海浪》片段。", "翻唱", s.now())
    assert s.turn == 0
    s.db.close()
    s = Store(path)
    c = Controller(s)
    try:
        q = "你刚才唱了哪首？"
        job = c.prepare(cid, q)
        assert "海浪" in rule_reply(job)
        assert "唱完" not in rule_reply(job)
        assert "海浪" in job["messages"][0]["content"]
        other = c.prepare(s.create(), q)
        assert "海浪" not in rule_reply(other)
        assert "海浪" not in str(other["messages"])
    finally:
        s.db.close()
