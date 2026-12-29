import shutil
import sqlite3
import sys
import threading
import wave

import pytest

from core.chat import Controller
from core.sound import candidates, command, sentences, spoken
from database.schema import MIGRATIONS
from database.store import Store
from services.audio import Engine, defaults, signature


@pytest.mark.parametrize(
    "text,action",
    [
        ("我不想听歌", ""),
        ("你为什么会唱歌", ""),
        ("歌词里有一句停一下", ""),
        ("我不要唱一段", ""),
        ("别唱了，继续讲 PID", "stop"),
        ("停止播放", "stop"),
        ("停一下", "pause"),
        ("我喜欢慢歌，放一首吧", "make"),
        ("肥鱼，给我唱一段《潮汐练习曲》的副歌", "make"),
        ("只听副歌", "make"),
        ("想听轻快的", "make"),
        ("把刚才那首唱完", "full"),
        ("清唱", "make"),
        ("换首", "next"),
        ("上一首", "prev"),
        ("从一分钟开始", "make"),
        ("今天先别用语音了", "mute"),
        ("恢复语音", "voice"),
        ("伴奏小一点，从刚才那里继续", "gain"),
        ("继续刚才那首", "resume"),
    ],
)
def test_commands(text, action):
    assert command(text)[0] == action


def test_lookup():
    song = dict(title="潮汐练习曲", alias="海,潮声", tags="轻快")
    rows = [song, dict(title="天空", alias="天", tags="安静")]
    assert candidates(rows, "唱一段《潮声》") == [song]
    assert candidates(rows, "想听轻快的") == [song]
    assert candidates(rows, "唱一段《陌生标题》") == []
    assert len(candidates([song, song], "唱《潮汐练习曲》")) == 2


def test_clean():
    text = (
        "**不**要超过 25 kg。"
        + chr(96) * 3
        + "print(123)"
        + chr(96) * 3
        + " https://example.invalid $$x=1$$"
    )
    assert "25 kg" in spoken(text)
    assert all(k not in spoken(text) for k in ["123", "http", "x=1"])


def test_flush():
    whole = "你好！今天这两个轮子终于可以停下来了。最后一步做了什么？没有句号"
    out = []
    for i in range(1, len(whole) + 1):
        new, _ = sentences(whole[len("".join(out)) : i], i == len(whole))
        out.extend(new)
    assert "".join(out) == whole and len(out) > 1


def test_migrate_and_cascade(tmp_path):
    path = tmp_path / "v2.sqlite"
    old = sqlite3.connect(path)
    old.executescript("".join(MIGRATIONS[:3]) + "PRAGMA user_version=3;")
    old.close()
    s = Store(path)
    assert list(tmp_path.glob("*.before-v3-*.sqlite"))
    c = Controller(s)
    job = c.prepare(1, "我喜欢牛奶")
    mid = c.finish(job, "收到", "离线规则")
    assert mid and not c.finish(job, "重复", "离线规则")
    with s.db:
        s.run("INSERT INTO voice_style VALUES(?,?)", mid, "HAPPY")
    s.delete(1)
    assert not s.rows("SELECT * FROM voice_style") and not s.rows("PRAGMA foreign_key_check")
    s.db.close()


@pytest.fixture
def engine(tmp_path):
    work = tmp_path / "任务"
    work.mkdir()
    return Engine(defaults(), work, threading.Event(), lambda s: None)


def test_cancel(engine):
    engine.stop.set()
    with pytest.raises(InterruptedError):
        engine.run(sys.executable, "-V")


def test_child_failure(engine):
    with pytest.raises(ValueError):
        engine.run(sys.executable, "-c", "raise SystemExit(3)")


def test_timeout(engine):
    with pytest.raises(ValueError):
        engine.run(sys.executable, "-c", "import time;time.sleep(3)", timeout=0.1)


@pytest.mark.parametrize("frames", [0, 16000, 16000 * 62])
def test_invalid_audio(engine, frames):
    if not shutil.which("ffmpeg"):
        pytest.skip("需要 FFmpeg")
    f = engine.work / "测试.wav"
    with wave.open(str(f), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes((b"\0\0" if frames <= 16000 else b"\xff\x0f") * frames)
    with pytest.raises(ValueError):
        engine.recognize(f)


def test_cache(engine):
    k = signature("song", 0, 25, 0)
    assert k != signature("song", 0, 25, 1)
    (engine.cache / (k + ".wav")).write_bytes(b"broken")
    assert not engine.hit(k, 25)


def test_no_consent(engine):
    with pytest.raises(ValueError, match="授权"):
        engine.make({}, 0, 5, 50)


def test_absent_models(engine):
    engine.cfg.update(root=str(engine.work), python="")
    assert "未配置" in engine.inspect()


def test_voice_profiles():
    from services.audio import singing_profile

    song = dict(shift=2, steps=20)
    old = singing_profile({"target": "demo.wav"}, song)
    assert old["steps"] == 50 and old["auto_f0"] and old["cfg_rate"] == 0.85 and old["shift"] == 0
    desktop = singing_profile({"target": "demo.wav", "sing_style": 1}, song)
    assert (
        desktop["steps"] == 20
        and not desktop["auto_f0"]
        and desktop["cfg_rate"] == 0.7
        and desktop["shift"] == 2
    )
    assert signature(old) != signature(desktop)
    assert not singing_profile({}, song)["legacy"]
