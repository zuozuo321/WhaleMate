"""测试解压、更换盘符及自选音色保留。"""

from services.audio import defaults, paths, portable_defaults


def test_portable_relocation(tmp_path):
    cfg = defaults()
    assert portable_defaults(tmp_path, cfg) == cfg
    for name in ["原始位置", "移动位置"]:
        exe = tmp_path / name / "Audio/runtime/python.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        cfg = portable_defaults(tmp_path / name, cfg)
        assert cfg["gsv"] and set(paths(cfg).values()) == {exe}
        assert cfg["target"] == str(tmp_path / name / "Audio/gsv/ref.wav")


def test_custom_reference(tmp_path):
    exe = tmp_path / "Audio/runtime/python.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    old = defaults() | {"target": "user.wav", "gsv": False, "fast_voice": True}
    cfg = portable_defaults(tmp_path, old)
    assert not cfg["gsv"] and cfg["target"] == "user.wav"
    assert old["root"] != cfg["root"]
