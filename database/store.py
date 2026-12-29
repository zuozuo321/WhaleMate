import json
import sqlite3
import time
from pathlib import Path

from app.paths import config
from database import archive
from database.schema import MIGRATIONS, V2_TABLES


def dump(value):
    return json.dumps(value, ensure_ascii=False)


class Connection(sqlite3.Connection):
    def __exit__(self, *args):
        result = super().__exit__(*args)
        if args[0] is None and getattr(self, "owner", None):
            archive.sync(self.owner)
        return result


class Store:
    """仅在主线程使用。外层业务代码用 with store.db 统一提交。"""

    def __init__(self, path: Path, clock=time.time, mode="dev"):
        self.mode = mode
        self.clock = clock
        self.archive_reads = 0
        self.archive_error = False
        self.archive = Path(path).parent / "archive" / "unimportant_memories.jsonl"
        self.path = path
        self.db = sqlite3.connect(path, timeout=3, factory=Connection)
        self.db.row_factory = sqlite3.Row
        self.run("PRAGMA foreign_keys=ON")
        if self.run("PRAGMA quick_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("文件损坏")
        version = self.run("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise sqlite3.DatabaseError("需要新版程序")
        if version and version < len(MIGRATIONS):
            backup = Path(path).with_suffix(f'.before-v{version}-{time.time_ns()}.sqlite')
            clone = sqlite3.connect(backup)
            try:
                self.db.backup(clone)
            finally:
                clone.close()
        for i, sql in enumerate(MIGRATIONS[version:], version + 1):
            self.db.executescript(f"BEGIN;{sql} PRAGMA user_version={i}; COMMIT;")
        self.cfg = config("default") | config("persona")
        self.cfg.update(
            {
                r["name"]: json.loads(r["value"])
                for r in self.rows("SELECT * FROM settings")
                if r["name"] in self.cfg
            }
        )
        self.db.owner = self
        if not self.chats():
            self.create()
        from core import points

        with self.db:
            if not self.rows("SELECT 1 FROM settings WHERE name='migrated_v2'"):
                points.import_facts(self)
                self.run("INSERT INTO settings VALUES('migrated_v2','1')")
                self.run("UPDATE messages SET hits='[]'")

    @property
    def state(self):
        return dict(self.run("SELECT * FROM space").fetchone())

    @property
    def turn(self):
        return self.state["turn"]

    def now(self):
        state = self.state
        return max(state["high"], self.clock() + state["shift"])

    def tick(self, now):
        self.run("UPDATE space SET high=max(high,?)", now)
        return self.state["high"]

    def advance(self, days=0, turns=0):
        if self.mode != "demo" or days < 0 or turns < 0:
            raise ValueError("只允许在演示空间向前推进")
        with self.db:
            self.run(
                "UPDATE space SET shift=shift+?,turn=turn+?,revision=revision+1",
                days * 86400,
                turns,
            )
            self.maintain()

    def maintain(self, now=None):
        from core import memory, points

        if self.cfg["memory"]:
            now = self.tick(self.now() if now is None else now)
            from core.episodes import flush

            flush(self, now)
            memory.expire(self, now)
            points.expire_layers(self, now)

    def live_facts(self):
        return self.rows("""SELECT m.* FROM memories m JOIN points p ON p.fact=m.id
            WHERE p.enabled AND p.layer!='归档' AND p.trust!='待确认' AND m.status='有效'
            ORDER BY m.updated_at DESC,m.id DESC""")

    def run(self, sql, *args):
        return self.db.execute(sql, args)

    def rows(self, sql, *args):
        return [dict(row) for row in self.run(sql, *args)]

    def save(self, params: dict):
        with self.db:
            self.run("UPDATE space SET revision=revision+1")
            for key, value in params.items():
                if key in self.cfg:
                    self.run("INSERT OR REPLACE INTO settings VALUES(?,?)", key, dump(value))
                    self.cfg[key] = value

    def chats(self, query: str = ""):
        if not query:
            return self.rows("SELECT * FROM conversations ORDER BY updated DESC,id DESC")
        # 使用 instr 而非 LIKE，% 和 _ 也能按原文搜索，不在侧栏展示隐私片段。
        return self.rows(
            """SELECT c.* FROM conversations c WHERE instr(lower(c.title),lower(?))
               OR EXISTS (SELECT 1 FROM messages m WHERE m.cid=c.id
                          AND instr(lower(m.content),lower(?)))
               ORDER BY c.updated DESC,c.id DESC""", query, query
        )

    def create(self, title="新会话"):
        with self.db:
            return self.run(
                "INSERT INTO conversations(title,updated) VALUES(?,?)", title, self.now()
            ).lastrowid

    def rename(self, cid, title):
        with self.db:
            self.run("UPDATE conversations SET title=? WHERE id=?", title, cid)

    def delete(self, cid=None):
        from core import memory, points

        with self.db:
            points.lose_sources(self, cid)
            memory.isolate(self)
            self.run("DELETE FROM daily_mood")
            if cid is None:
                self.run("DELETE FROM conversations")
                self.run("DELETE FROM emotion_history")
                self.run("DELETE FROM emotion_state")
            else:
                self.run("DELETE FROM conversations WHERE id=?", cid)
            if not self.chats():
                self.create()

    def history(self, cid, limit=100, before=2**62, context=False):
        return self.rows(
            """SELECT * FROM messages WHERE cid=? AND id<? AND
            (?=0 OR (reusable=1 AND kind IN ('用户','模型','离线规则')))
            ORDER BY id DESC LIMIT ?""",
            cid,
            before,
            context,
            limit,
        )[::-1]

    def add(self, cid, role, text, kind, now, parent=None, sticker=None):
        self.run("UPDATE conversations SET updated=? WHERE id=?", now, cid)
        return self.run(
            "INSERT INTO messages(cid,role,content,kind,created,parent,sticker) VALUES(?,?,?,?,?,?,?)",
            cid,
            role,
            text,
            kind,
            now,
            parent,
            sticker,
        ).lastrowid

    def events(self, since):
        return [
            (r["created"], r["content"] or "来源会话已删除", json.loads(r["detail"]))
            for r in self.rows(
                "SELECT e.*,m.content FROM emotion_history e LEFT JOIN messages m ON e.source=m.id WHERE e.created>=? ORDER BY e.created,e.id",
                since,
            )
        ]

    def facts(self):
        return self.rows("SELECT * FROM memories ORDER BY updated_at DESC,id DESC")

    def backup(self, path):
        with sqlite3.connect(path) as target:
            self.db.backup(target)
        target.close()

    def export(self, path):
        tables = (
            "conversations",
            "messages",
            "emotion_state",
            "emotion_history",
            "memories",
            "settings",
            "sticker_history",
        ) + V2_TABLES
        data = {name: self.rows("SELECT * FROM " + name) for name in tables}
        for r in data["messages"]:
            if not r["reusable"]:
                r.update(content="已隔离", hits="[]")
        for r in data["conversations"]:
            if any(not m["reusable"] and m["cid"] == r["id"] for m in data["messages"]):
                r["title"] = "会话 " + str(r["id"])
        Path(path).write_text(dump(data), encoding="utf-8")

    def message(self, source):
        rows = self.rows("SELECT content FROM messages WHERE id=?", source)
        return rows[0]["content"] if rows else None
