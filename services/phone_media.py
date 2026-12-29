"""手机音频由电脑制作。文件只能按已验证的消息编号取得。"""

import shutil
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from services.audio import Engine
from services.request_song import local, resolve


def produce(base, cfg, stop, text, mood, title, songs, gain, existing):
    work = Path(tempfile.mkdtemp(prefix="phone-", dir=base))
    try:
        engine = Engine(cfg, work, stop, lambda _: None)
        song = None
        if existing:
            source = existing
        elif title:
            matches = local(songs, title)
            if matches:
                song = min(matches, key=lambda r: r["type"] != "干声")
            elif cfg.get("online_songs", True):
                song, reason, _ = resolve(engine, title)
                if not song:
                    raise ValueError(reason)
            else:
                raise ValueError("本地曲库未找到该歌曲")
            end = song["duration"]
            clip = any(word in text for word in ("一段", "片段", "试听", "几句"))
            pair, _ = engine.make_preview(song, 0, min(end, 25) if clip else end, gain, False, clip)
            source = pair[0 if "清唱" in text else 1]
        else:
            source = engine.speak(text, mood)
        engine.check()
        result = work / "mobile.mp3"
        engine.ff("-i", source, "-vn", "-codec:a", "libmp3lame", "-b:a", "160k", result)
        engine.check()
        return result.read_bytes(), song
    finally:
        shutil.rmtree(work, ignore_errors=True)


class PhoneMedia:
    def __init__(self, w):
        self.w = w
        self.s = w.store
        self.pool = ThreadPoolExecutor(1)
        self.task = None
        self.stop = threading.Event()
        self.error = ""
        self.base = w.audio.base
        self.folder = self.base / "phone"
        self.folder.mkdir(exist_ok=True)
        with self.s.db:
            self.s.run("""CREATE TABLE IF NOT EXISTS mobile_media(
                mid INTEGER PRIMARY KEY REFERENCES messages ON DELETE CASCADE,
                file TEXT NOT NULL)""")
        self.clean()

    def clean(self):
        keep = {r["file"] for r in self.s.rows("SELECT file FROM mobile_media")}
        for path in self.folder.glob("*.mp3"):
            if path.name not in keep:
                path.unlink(missing_ok=True)

    def register(self, mid, path):
        path = Path(path).resolve()
        if path.parent not in (self.folder.resolve(), (self.base / "tracks").resolve()):
            return
        with self.s.db:
            self.s.run("INSERT OR REPLACE INTO mobile_media VALUES(?,?)", mid, path.name)

    def file(self, mid):
        row = self.s.run("SELECT file FROM mobile_media WHERE mid=?", mid).fetchone()
        if row:
            name = row[0]
            folder = self.folder if name.endswith(".mp3") else self.base / "tracks"
            path = folder / name
            if path.is_file() and path.resolve().parent == folder.resolve():
                return path

    def start(self, cid, mid, title="", existing=None):
        if self.task:
            return
        row = self.s.rows("SELECT * FROM messages WHERE id=? AND cid=?", mid, cid)
        if not row:
            return
        self.error = ""
        self.stop = threading.Event()
        mood = self.s.run("SELECT mood FROM voice_style WHERE mid=?", mid).fetchone()
        future = self.pool.submit(
            produce,
            self.base,
            self.w.audio.cfg.copy(),
            self.stop,
            row[0]["content"],
            mood[0] if mood else "NEUTRAL",
            title,
            self.w.music.rows() if title else [],
            self.w.music.gain.value(),
            existing,
        )
        self.task = (future, cid, mid, title)

    def check(self):
        if not self.task or not self.task[0].done():
            return
        future, cid, mid, title = self.task
        self.task = None
        if not self.s.rows("SELECT id FROM messages WHERE id=? AND cid=?", mid, cid):
            return
        try:
            data, song = future.result()
            with self.s.db:
                if title:
                    import json

                    if (
                        song
                        and not song.get("id")
                        and not any(
                            r.get("sha256") == song.get("sha256") for r in self.w.music.rows()
                        )
                    ):
                        self.s.run(
                            "INSERT INTO songs(body) VALUES(?)",
                            json.dumps(song, ensure_ascii=False),
                        )
                    mid = self.s.add(
                        cid,
                        "assistant",
                        f"《{title}》已制作好，点击播放。",
                        "手机翻唱",
                        self.s.now(),
                    )
                path = self.folder / f"{mid}.mp3"
                path.write_bytes(data)
                self.s.run("INSERT OR REPLACE INTO mobile_media VALUES(?,?)", mid, path.name)
        except Exception as exc:
            self.error = (
                str(exc)[:100]
                if isinstance(exc, ValueError)
                else "音频制作失败，请检查电脑音频环境"
            )
            if title:
                with self.s.db:
                    self.s.add(cid, "assistant", self.error, "系统错误", self.s.now())
        if not self.w.job:
            self.w.refresh()

    def cancel(self):
        self.stop.set()
        self.task = None
        self.error = ""
