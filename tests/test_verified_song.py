import json
import pytest
import httpx
from services.verified_song import track_id, versions, preferred, media_url, checked, acquire
from services.catalog import item, SOURCES


def sample():
    return item(SOURCES[0], "雨爱(清唱版)", "演唱者", "https://music.163.com/#/song?id=123")


def test_versions():
    row = sample()
    assert versions("雨爱", [row, row, dict(row, title="别的歌")]) == [row]
    assert versions("樱花草", [row]) == []
    assert not track_id(dict(row, page="https://other.example/song?id=123"))


def test_scope(tmp_path):
    assert not preferred(tmp_path, "雨爱")
    p = tmp_path / "song_permissions.json"
    row = dict(title="雨爱（清唱版）", artist="甲", id="123", allowed=True)
    p.write_text(json.dumps([row]))
    assert track_id(preferred(tmp_path, "雨爱")) == "123"
    assert not preferred(tmp_path, "樱花草")
    assert not preferred(tmp_path, "乙的雨爱")
    p.write_text(json.dumps([dict(row, allowed=False)]))
    assert not preferred(tmp_path, "雨爱")


def test_wrong_version():
    with pytest.raises(ValueError):
        acquire(None, sample(), "雨爱", "456")


@pytest.mark.parametrize(
    "url",
    [
        "https://music.163.com/404",
        "https://127.0.0.1/a.mp3",
        "https://m123.music.126.net.example.com/a.mp3",
        "https://m123.music.126.net/index.html",
        "https://user@m123.music.126.net/a.mp3",
    ],
)
def test_invalid_media(url):
    with httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(302, headers={"location": url}))
    ) as c:
        with pytest.raises(ValueError):
            media_url(c, sample())


def test_https_only():
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(302, headers={"location": "http://m10.music.126.net/a.mp3"})
        )
    ) as c:
        assert media_url(c, sample()) == "https://m10.music.126.net/a.mp3"


@pytest.mark.parametrize(
    "mime,size,status",
    [
        ("text/html", 100, 200),
        ("audio/mpeg", 0, 200),
        ("audio/mpeg", 100, 206),
        ("audio/mpeg", 500000000, 200),
    ],
)
def test_bad_body(mime, size, status):
    reply = httpx.Response(
        status,
        request=httpx.Request("GET", "https://example.org/"),
        headers={"content-type": mime, "content-length": str(size)},
    )
    with pytest.raises(ValueError):
        checked(reply)


def test_public_fallback(monkeypatch):
    from services import verified_song as songs
    from types import SimpleNamespace
    calls = []
    def attempt(engine, row, title, sid, *, public):
        assert public
        calls.append(sid)
        if sid == "123":
            raise ValueError("无公开音轨")
        return row
    monkeypatch.setattr(songs, "acquire", attempt)
    dry = sample()
    mix = dict(dry, dry=False, title="雨爱", page=dry["page"].replace("123","456"))
    engine = SimpleNamespace(check=lambda: None)
    assert songs.public_track(engine, "雨爱", [mix, dry, dry]) == mix
    assert calls == ["123", "456"]


def test_public_cancel():
    from services.verified_song import public_track
    class Cancelled:
        def check(self):
            raise InterruptedError
    with pytest.raises(InterruptedError):
        public_track(Cancelled(), "雨爱", [sample()])
