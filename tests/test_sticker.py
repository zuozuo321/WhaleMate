from core import sticker


def test_off():
    assert sticker.choose("HAPPY", "开心", [], 0) is None


def test_avoid():
    assert sticker.choose("HAPPY", "开心", ["0.gif"], 100) == "6.png"
    assert sticker.choose("HAPPY", "开心", ["0.gif", "6.png"], 100) is None


def test_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(sticker, "ROOT", tmp_path)
    assert sticker.choose("HAPPY", "开心", [], 100) is None


def test_asset():
    assert sticker.choose("CARING", "难过", ["9.png"], 100) == "4.gif"
