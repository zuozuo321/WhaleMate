"""python -m scripts.music_verify。生成自制音阶，验证真实处理链，不采集或外放。"""

import tempfile
import threading
import time
from pathlib import Path

from services.audio import Engine, defaults


def check(base: Path):
    cfg = defaults()
    start = time.monotonic()

    def report(text):
        print(f"{time.monotonic() - start:.3f}s {text}", flush=True)

    def engine():
        return Engine(cfg, Path(tempfile.mkdtemp(dir=base)), threading.Event(), report)

    ref = engine().speak("今天的阳光很好，我们一起研究小车的轮子为什么转动。", "NEUTRAL")
    cfg["target"] = str(ref)
    syllable = engine().speak("啦", "NEUTRAL")
    e = engine()
    for i, rate in enumerate((22050, 24750, 27800, 33040, 29434, 27800, 24750, 22050)):
        e.ff(
            "-i",
            syllable,
            "-af",
            f"aresample=22050,asetrate={rate},aresample=44100,apad,atrim=duration=0.66,afade=t=out:st=0.58:d=0.08",
            base / f"{i}.wav",
        )
    (base / "notes.txt").write_text(
        "".join(f"file '{n}.wav'\n" for n in range(8)), encoding="ascii"
    )
    e.ff("-f", "concat", "-i", base / "notes.txt", base / "自制音阶.wav")
    e.ff(
        "-i",
        base / "自制音阶.wav",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=196:duration=5.28",
        "-filter_complex",
        "amix",
        "-ac",
        2,
        base / "混音.wav",
    )
    song = dict(
        authorized=True, src=str(base / "混音.wav"), type="混音", shift=0, steps=20, level=100
    )
    report("开始全链路")
    voice, mix = engine().make(song, 0, 5.28, 50)
    assert voice != mix
    assert abs(e.validate(mix) - 5.28) < 0.02
    report("混音完成")
    second, remix = engine().make(song, 0, 5.28, 30)
    assert second == voice and remix != mix
    report("重混完成")
    e.ff("-stream_loop", 6, "-i", base / "自制音阶.wav", base / "长干声.wav")
    song.update(src=str(base / "长干声.wav"), type="干声")
    report("长干声开始")
    long, dry = engine().make(song, 0, 36.96, 55)
    assert long == dry and abs(e.validate(dry) - 36.96) < 0.02
    report("长干声通过")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory))
