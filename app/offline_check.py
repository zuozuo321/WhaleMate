"""离线版真实自检。仅处理临时合成素材，始终不外放、不读个人库。"""

import tempfile
import threading
from pathlib import Path

from services.audio import Engine, WORKERS, defaults


def verify_offline():
    report = Path(tempfile.gettempdir()) / "WhaleMate231-test.txt"

    def record(line):
        with report.open("a", encoding="utf8") as stream:
            stream.write(line + "\n")

    report.write_text("WhaleMate 离线自检\n", encoding="utf8")
    cfg = defaults()
    if not cfg.get("gsv"):
        record("缺少离线运行目录")
        return 40
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            base = Path(tmp)

            def engine():
                return Engine(
                    cfg.copy(), Path(tempfile.mkdtemp(dir=base)), threading.Event(), record
                )

            step = 41
            phrase = "今天的阳光很好，我们一起研究小车的轮子为什么转动。"
            voice = engine().speak(phrase, "NEUTRAL")
            step = 42
            text, confidence, _, _ = engine().recognize(voice)
            if "阳光" not in text or confidence < -0.8:
                raise ValueError("识别不匹配")
            record("识别文本匹配")
            WORKERS["asr"].close()
            WORKERS["tts"].close()
            step = 43
            cfg["gsv"] = False
            backup = engine().speak(phrase, "NEUTRAL")
            WORKERS["tts"].close()
            step = 44
            e = engine()
            src = base / "sample.wav"
            e.ff(
                "-i",
                backup,
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=196:duration=5",
                "-filter_complex",
                "[0:a]apad,atrim=duration=5[v];[v][1:a]amix",
                "-ar",
                44100,
                "-ac",
                2,
                src,
            )
            song = dict(authorized=True, src=str(src), type="混音", shift=0, steps=20, level=100)
            vocal, mix = e.make(song, 0, 5, 50)
            if vocal == mix or abs(e.validate(mix) - 5) > 0.02:
                raise ValueError("混音长度不符")
            record("PASS · 5 秒混音通过")
            return 0
    except Exception as exc:
        record(
            f"FAIL {step} · {type(exc).__name__} · {exc if isinstance(exc, ValueError) else '请检查运行目录'}"
        )
        return step
    finally:
        for worker in WORKERS.values():
            worker.close()
