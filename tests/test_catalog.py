import shutil
import threading
import wave

import pytest

from services import catalog as api
from services.audio import Engine, defaults


@pytest.mark.parametrize(
    "title,expected",
    [
        ("晴天 清唱", True),
        ("无伴奏合唱", True),
        ("a cappella", True),
        ("Acapella", True),
        ("vocalS only", True),
        ("纯伴奏", False),
        ("非清唱", False),
        ("清唱 remix", False),
        ("单曲", False),
    ],
)
def test_type(title, expected):
    assert api.dry(title) == expected


@pytest.mark.parametrize(
    "license,expected",
    [
        ("licenses/by/4.0", True),
        ("licenses/by-sa/3.0", True),
        ("publicdomain/zero/1.0", True),
        ("licenses/by-nd/3.0", False),
        ("licenses/by-nc/4.0", True),
        ("licenses/by-nc-sa/2.5", True),
        ("licenses/by-nc-nd/4.0", False),
        ("licenses/by-nc/4.5", False),
    ],
)
def test_rights(license, expected):
    r = api.item(api.SOURCES[3], "demo", "", "", "https://creativecommons.org/" + license + "/")
    assert api.permitted(r) == expected
    r["source"] = "B 站"
    assert not api.permitted(r)


def test_redirects():
    assert api.safe("https://dn710308.ca.archive.org/test", True)
    for u in [
        "http://archive.org/a",
        "https://archive.org.example.org/a",
        "https://127.0.0.1/",
        "https://user@archive.org/",
    ]:
        assert not api.safe(u, True)


def test_partial(monkeypatch, tmp_path):
    def fetch(s, q):
        if s == "B 站":
            raise ValueError("offline")
        return [api.item(s, "歌", "", "a"), api.item(s, "歌 清唱", "", "b")]

    monkeypatch.setattr(api, "fetch", fetch)
    rows, status = api.discover(
        "", api.SOURCES[:2], Engine(defaults(), tmp_path, threading.Event(), print)
    )
    assert rows[0]["dry"] and len(rows) == 2 and "暂不可用" in status["B 站"]


def test_scan(tmp_path):
    if not shutil.which("ffprobe"):
        pytest.skip("ffprobe")
    folder = tmp_path / "测试目录"
    folder.mkdir()
    f = folder / "无伴奏.wav"
    with wave.open(str(f), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(b"\x55\x12" * 20000)
    (folder / "bad.wav").write_bytes(b"corrupt")
    engine = Engine(defaults(), tmp_path, threading.Event(), print)
    rows, errors = api.scan(engine, folder, set())
    assert len(rows) == 1 and errors == 1 and rows[0]["type"] == "干声"
    assert api.scan(engine, folder, {str(f)})[0] == []
    assert f.exists()


def test_platform_search(monkeypatch):
    def response(c, url, **kwargs):
        if "bilibili" in url:
            return {
                "code": 0,
                "data": {"result": [dict(title="<em>清唱</em>", author="小林", bvid="BV11abcd")]},
            }
        return {
            "code": 200,
            "result": {"songs": [dict(name="歌", artists=[dict(name="甲")], id=12)]},
        }

    monkeypatch.setattr(api, "get", response)
    for s in api.SOURCES[:2]:
        row = api.fetch(s, "test")[0]
        assert row["page"].startswith("https://") and not row["media"] and not api.permitted(row)


def test_saved_version(tmp_path):
    from services.verified_song import preferred, remember_version
    row = api.item(api.SOURCES[0], "海浪（清唱版）", "小蓝", "https://music.163.com/#/song?id=123")
    remember_version(tmp_path, row)
    remember_version(tmp_path, row)
    assert preferred(tmp_path, "海浪") == row
    assert preferred(tmp_path, "海洋") is None
    file = tmp_path / "song_permissions.json"
    assert file.read_text("utf8").count('"123"') == 1
    file.write_text("bad", "utf8")
    with pytest.raises(ValueError):
        remember_version(tmp_path, row)
    assert file.read_text("utf8") == "bad"
