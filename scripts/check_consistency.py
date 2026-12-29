"""python -m scripts.check_consistency 已授权的参考音频.wav"""
import hashlib
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

from services.audio import Engine, WORKERS, defaults


def verify(reference: Path):
    sentence = "诶，你听听这句话。今天的声音，比昨天自然一点了吗？"
    cases = [(sentence, "NEUTRAL"), ("今晚吃什么呀？", "CURIOUS"),
             (sentence, "CARING"), (sentence, "HAPPY")]
    with TemporaryDirectory() as folder:
        work = Path(folder) / "speech"
        work.mkdir()
        config = defaults() | {"ref": str(reference.resolve(strict=True))}
        engine = Engine(config, work, threading.Event(), print)
        hashes = []
        try:
            for text, mood in cases:
                wav = engine.speak(text, mood)
                hashes.append(hashlib.sha256(wav.read_bytes()).hexdigest())
                print(mood, engine.probe(wav), hashes[-1])
            if not (hashes[0] == hashes[2] == hashes[3] != hashes[1]):
                raise RuntimeError("本机重复合成未达到逐字节一致")
        finally:
            for worker in WORKERS.values():
                worker.close()


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
