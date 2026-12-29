import wave
from services.tone import extend_gaps, filters


def test_bypass():
    assert filters([0]*6) == ""


def test_pause(tmp_path):
    src, dst = tmp_path/"a.wav", tmp_path/"b.wav"
    voice = (1000).to_bytes(2,"little")*4000
    silence = bytes(4000)
    with wave.open(str(src),"wb") as w:
        w.setparams((1,2,10000,0,"NONE",""))
        w.writeframes(silence+voice+silence+voice+silence)
    extend_gaps(src, dst, 100)
    with wave.open(str(dst),"rb") as r:
        assert r.readframes(20000) == silence+voice+silence+bytes(2000)+voice+silence

def test_mood_is_opt_in(tmp_path, monkeypatch):
    # 只检查传入模型的参数，实际音频一致性另用本机模型验证。
    import threading
    from services.audio import Engine, defaults
    engine = Engine(defaults() | {"fast_voice": True}, tmp_path, threading.Event(), lambda _: None)
    monkeypatch.setattr("services.tone.protect_ending", lambda path: path)
    calls = []
    monkeypatch.setattr(engine, "infer", lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(engine, "validate", lambda path: None)
    for mood in ("NEUTRAL", "CARING", "HAPPY"):
        engine.speak("你好，今天怎么样？", mood)
    assert calls[0] == calls[1] == calls[2]
    engine.cfg["expressive"] = True
    engine.speak("你好，今天怎么样？", "CARING")
    assert calls[-1]["speed"] < 1

def test_tail_exact_pcm_and_no_double_padding(tmp_path):
    from services.tone import protect_ending
    for rate in (16000, 24000, 48000):
        src = tmp_path / f"{rate}.wav"
        last_word = (750).to_bytes(2, "little") * rate
        with wave.open(str(src), "wb") as out:
            out.setparams((1, 2, rate, 0, "NONE", ""))
            out.writeframes(last_word + bytes(rate // 5))
        padded = protect_ending(src)
        assert protect_ending(padded) == padded
        with wave.open(str(padded)) as r:
            assert r.readframes(rate) == last_word
            assert r.readframes(rate) == bytes(2 * rate * 9 // 10)
