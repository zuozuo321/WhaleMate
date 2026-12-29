import json

from core import emotion, episodes, memory, retrieval
from core import sticker as library
from core.context import context


def clean(text: str) -> str:
    text = text.replace("\x00", "").strip()
    if not text or len(text) > 4000:
        raise ValueError("请输入 1 到 4000 个字符。")
    return text


class Controller:
    def __init__(self, store):
        self.s = store

    def prepare(self, cid, text, now=None, retry_id=None):
        s = self.s
        cfg = s.cfg.copy()
        text = clean(text)
        if memory.sensitive(text):
            raise ValueError("疑似含敏感信息，请先移除凭据、联系方式或长串数字。")
        now = max(s.state["high"], now if now is not None else s.now())
        if retry_id:
            old = s.rows("SELECT * FROM turns WHERE source=?", retry_id)
            last = s.history(cid, 2)
            if not old or not any(
                r["id"] == retry_id
                and r["role"] == "user"
                and r["content"] == text
                and r["reusable"]
                for r in last
            ):
                raise ValueError("历史上下文已隔离，不能重试此消息。")
        with s.db:
            s.maintain(now)
        mode = retrieval.intent(text, emotion.analyze(text))
        pack = {}
        if s.cfg["memory"] and not (
            retrieval.BAN.search(text)
            or retrieval.FORGET.match(text)
            or retrieval.CORRECT.search(text)
        ):
            if retry_id:
                pack = json.loads(
                    s.run("SELECT context FROM turns WHERE source=?", retry_id).fetchone()[0]
                )
            else:
                pack = retrieval.retrieve(s, cid, text, now, 2**62, mode)
        with s.db:
            if retry_id:
                source = retry_id
                s.run("UPDATE turns SET generation=generation+1 WHERE source=?", source)
                s.run("DELETE FROM messages WHERE parent=?", source)
            else:
                if not s.history(cid, 1):
                    s.run(
                        "UPDATE conversations SET title=? WHERE id=? AND title='新会话'",
                        text[:16],
                        cid,
                    )
                source = s.add(cid, "user", text, "用户", now)
                s.run("UPDATE space SET turn=turn+1,revision=revision+1")
                s.run("INSERT INTO turns(source,num) VALUES(?,?)", source, s.turn)
            event = emotion.observe(s, source, text, now)
            job = episodes.prepare(s, cid, text, source, event, now, bool(retry_id), pack, mode)
            if job["notice"]:
                cfg["online"] = False
            state = emotion.apply_feedback(s, event["after"], now)
            history = s.history(cid, cfg["context"], source, True)
            generation = s.run("SELECT generation FROM turns WHERE source=?", source).fetchone()[0]
            # 实际播放事件单独检索，不增加用户轮数，也不作为用户事实。
            songs = s.rows(
                "SELECT content FROM messages WHERE cid=? AND kind='翻唱' "
                "AND reusable=1 AND id<? ORDER BY id DESC LIMIT 1", cid, source
            )
            song = songs[0]["content"] if songs else ""
            job.update(
                song=song,
                source=source,
                cid=cid,
                text=text,
                cfg=cfg,
                generation=generation,
                state=state,
                analysis=event["analysis"],
                previous=next((r["content"] for r in reversed(history) if r["role"] == "user"), ""),
                messages=context(cfg, history, text, state, pack, song),
            )
            return job

    def finish(self, job, reply, kind, now=None):
        with self.s.db:
            source = job["source"]
            if not self.s.rows("SELECT 1 FROM messages WHERE id=? AND cid=?", source, job["cid"]):
                return
            if not self.s.rows(
                """SELECT 1 FROM turns WHERE source=? AND generation=?
                AND NOT EXISTS(SELECT 1 FROM messages WHERE parent=?)""",
                source,
                job["generation"],
                source,
            ):
                return
            if kind in ("离线规则", "模型"):
                self.s.run("UPDATE turns SET processed=1 WHERE source=?", source)
            sticker = None
            if job["cfg"]["stickers"] and kind in ("离线规则", "模型"):
                recent = [
                    r["sticker"]
                    for r in self.s.rows(
                        "SELECT sticker FROM sticker_history ORDER BY id DESC LIMIT 3"
                    )
                ]
                sticker = library.choose(
                    job["state"]["current_mood"],
                    job["text"] + reply,
                    recent,
                    job["cfg"]["frequency"],
                )
            mid = self.s.add(
                job["cid"], "assistant", reply, kind, now or self.s.now(), source, sticker
            )
            if not self.s.rows("SELECT 1 FROM messages WHERE id=? AND reusable=1", source):
                self.s.run("UPDATE messages SET reusable=0 WHERE id=?", mid)
            if job.get("pack", {}).get("archived"):
                self.s.run("UPDATE messages SET reusable=0 WHERE id=?", mid)
            if sticker:
                self.s.run("INSERT INTO sticker_history(sticker,message) VALUES(?,?)", sticker, mid)
            return mid
