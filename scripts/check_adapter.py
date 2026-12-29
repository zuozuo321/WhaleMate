"""仅限本机已安装 V5 环境。用虚构句子实测不同权重与恢复后的逐字节一致性。"""
from hashlib import sha256
from pathlib import Path
from threading import Event
import time

from services.audio import Engine, defaults, WORKERS


def verify():
    root = Path("build/qa230/weights").resolve()
    root.mkdir(exist_ok=True, parents=True)
    engine = Engine(defaults() | {"gsv": True}, root, Event(), print)
    hashes = []
    try:
        for index, weight in enumerate((100, 100, 70, 115, 0, 100, 100)):
            engine.cfg["lora"] = weight
            start = time.monotonic()
            clip = engine.speak("今天的声音，比昨天自然一点了吗？", "NEUTRAL")
            payload = clip.read_bytes()
            hashes.append(sha256(payload).hexdigest())
            (root / f"{index}-{weight}.wav").write_bytes(payload)
            print(weight, engine.probe(clip), hashes[-1][:16], round(time.monotonic()-start, 2), flush=True)
        if len(set(hashes[1:5])) != 4 or hashes[1] != hashes[-1] or hashes[-2] != hashes[1]:
            raise RuntimeError("权重切换或恢复验证失败，请检查实际模型与运行环境。")
    finally:
        WORKERS["tts"].close()


if __name__ == "__main__":
    verify()
