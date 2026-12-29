"""聊天点歌不应把无关对话上传，也不能把未转换的音轨当成翻唱。"""

import threading

import pytest

from core.sound import command
from services.audio import Engine, NoVocals, defaults
from services.request_song import local, match, parse_title, select_file


@pytest.mark.parametrize(
    "text,title",
    [
        ("大肥鱼，唱一段《潮汐练习曲》", "潮汐练习曲"),
        ("给我唱一首晴天", "晴天"),
        ("请唱《Yesterday》", "Yesterday"),
        ("点歌：夜曲", "夜曲"),
        ("我想听你唱稻香", "稻香"),
        ("帮我唱周杰伦的晴天", "周杰伦的晴天"),
        ("唱完整版《大海》", "大海"),
        ("来一首明天会更好", "明天会更好"),
    ],
)
def test_explicit(text, title):
    assert command(text)[0] == "make" and parse_title(text) == title


@pytest.mark.parametrize(
    "text",
    [
        "唱首歌",
        "只听副歌",
        "把刚才那首唱完",
        "唱一段",
        "唱一首",
        "给我唱首歌吧",
        "唱我的密码是123456",
        "唱晴天，我叫小林",
    ],
)
def test_no_search(text):
    assert not parse_title(text)


@pytest.mark.parametrize(
    "text",
    [
        "我不喜欢你唱《晴天》",
        "你会唱《晴天》吗",
        "别唱《稻香》",
        "你为什么会唱歌",
        "我昨天听他唱《稻香》",
        "歌词里有一句唱一首歌",
    ],
)
def test_not_request(text):
    assert not command(text)[0]


def test_match():
    assert match("Sky", "Artist - Sky (Acapella)", "Artist")
    assert not match("Sky", "Skyline")
    assert select_file(
        ["01-345-Artist-Sky.mp3", "02-Artist-Sky_Remix.mp3"], "Sky", "Artist"
    ).startswith("01")
    assert not select_file(["wrong.wav", "wrong2.mp3"], "Sky", "Artist")


def test_local(tmp_path):
    f = tmp_path / "a.wav"
    f.touch()
    row = dict(src=str(f), authorized=True, alias="星光", title="星星")
    assert local([row], "星光") == [row]
    assert not local([dict(row, authorized=False)], "星光")
    f.unlink()
    assert not local([row], "星星")


def test_skip_quiet(tmp_path, monkeypatch):
    e = Engine(defaults(), tmp_path, threading.Event(), lambda msg: None)
    calls = []

    def make(r, start, end, *args):
        calls.append(start)
        if start < 25:
            raise NoVocals()
        return ("v", "m")

    monkeypatch.setattr(e, "make", make)
    assert e.make_preview(dict(duration=95), 0, 25, 20, False, True)[1] == (25, 50)
    assert calls == [0, 25]
    with pytest.raises(NoVocals):
        e.make_preview(dict(duration=95), 0, 25, 20, False, False)
