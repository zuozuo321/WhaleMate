"""从临时课堂空间取真实规则回复，再走本机的说话引擎。不读取日常库。"""
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from app.demo import seed
from core.chat import Controller
from database.store import Store
from services.audio import Engine, WORKERS, defaults
from services.clients import rule_reply


def samples(store):
    seed(store)
    controller = Controller(store)
    history = store.history(next(c["id"] for c in store.chats() if c["title"] == "社团小车实验"))
    result = {"trouble": history[1]["content"]}
    cid = store.create()
    for key, question in [
        ("recall", "你还记得上次打滑的是哪侧车轮吗？"),
        ("success", "小车终于能跑直线了！"),
        ("hello", "小鲸鱼"),
        ("pool", "你会游泳吗？"),
        ("bye", "晚安"),
    ]:
        job = controller.prepare(cid, question)
        result[key] = rule_reply(job)
        controller.finish(job, result[key], "离线规则")
    return result


def record(out):
    random.seed(230)
    out.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory() as tmp:
        s = Store(Path(tmp)/"qa.sqlite", mode="demo")
        try:
            text = samples(s)
            base = Path(tmp)/"audio"
            base.mkdir()
            e = Engine(defaults() | {"gsv":True, "calibrate":True}, base, Event(), print)
            for name, line in text.items():
                print(name, line, flush=True)
                f = e.speak(line, "NEUTRAL")
                (out/(name+".wav")).write_bytes(f.read_bytes())
            (out/"lines.json").write_text(json.dumps(text, ensure_ascii=False,indent=2),"utf8")
        finally:
            WORKERS["tts"].close()
            s.db.close()


if __name__ == "__main__":
    record(Path("build/qa230/recordings"))
