"""只读解析用户选择的旧机器人会话或明文导出。所有写入限于新库。"""

import csv
import io
import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from core import memory, points, retrieval

LIMIT = 5000
DATABASE = {".db", ".sqlite", ".sqlite3"}
DATE = r"\d{4}[-/]\d{1,2}[-/]\d{1,2}[ T]\d{1,2}:\d{2}(?::\d{2})?"
LINE = re.compile(rf"^(?:\[?({DATE})\]?\s+)?([^：:\n]{{1,60}})[：:]\s*(.*)$")
HEADER = re.compile(rf"^(?:({DATE})\s+(.+?)|(.+?)\s+({DATE}))$")


@dataclass(frozen=True)
class Row:
    sender: str
    text: str
    stamp: str = ""


def legacy(path: Path, chat=None):
    # 不执行旧项目的 connect()，因为它会改写日志模式和表结构。
    with closing(
        sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True, timeout=2)
    ) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        tables = {x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "turns" not in tables:
            raise ValueError("只支持旧大肥鱼 turns 记录库，请勿选择微信客户端数据库。")
        if chat is None:
            return db.execute(
                "SELECT chat,count(*) FROM turns GROUP BY chat ORDER BY max(id) DESC"
            ).fetchall()
        rows = [
            Row(role, body, stamp)
            for role, body, stamp in db.execute(
                "SELECT role,body,stamp FROM turns WHERE chat=? AND role IN ('user','assistant') ORDER BY id LIMIT ?",
                (chat, LIMIT + 1),
            )
        ]
        return checked(rows)


def checked(rows):
    if len(rows) > LIMIT:
        raise ValueError("一次最多导入 5000 条，请按日期拆分。")
    if not rows:
        raise ValueError("没有找到带发送者的文字消息。可使用“我：你好”这样的格式。")
    if any(
        not isinstance(r.text, str)
        or not isinstance(r.stamp, str)
        or any("\x00" in v or re.search(r"[\ud800-\udfff]", v) for v in (r.sender, r.text, r.stamp))
        for r in rows
    ):
        raise ValueError("记录含无法读取的字符，请检查文件编码。")
    return rows


def from_dict(item):
    if not isinstance(item, dict):
        return None
    fields = {str(k).strip().lower(): v for k, v in item.items()}

    def pick(names):
        for key in names.split():
            if fields.get(key) not in (None, ""):
                return str(fields[key]).strip()
        return ""

    sender = pick("role sender name nickname 发送者 发言人 昵称 发送人")
    flag = pick("issender is_sender 是否发送")
    if not sender and flag in ("0", "1"):
        sender = "user" if flag == "1" else "assistant"
    text = pick("body content text message strcontent 消息内容 内容 消息")
    stamp = pick("stamp timestamp time createtime strtime datetime 时间 发送时间")
    if sender and text:
        return Row(sender, text, stamp)


def parse(text: str, ext=".txt"):
    if len(text) > 8 * 1024 * 1024:
        raise ValueError("内容过长，请按日期拆分。")
    text = text.lstrip("\ufeff").strip()
    ext = ext.lower()
    if ext in (".csv", ".json", ".jsonl"):
        if ext == ".csv":
            data = csv.DictReader(io.StringIO(text))
        elif ext == ".jsonl":
            data = (json.loads(line) for line in text.splitlines() if line.strip())
        else:
            data = json.loads(text)
            if isinstance(data, dict):
                data = data.get("messages", data.get("turns", [data]))
        return checked([r for obj in data if (r := from_dict(obj))])
    rows = []
    pending = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if pending:
            rows.append(Row(pending[0], line, pending[1]))
            pending = None
        elif m := HEADER.fullmatch(line):
            pending = (m[2] or m[3], m[1] or m[4])
        elif m := LINE.fullmatch(line):
            if m[3]:
                rows.append(Row(m[2].strip(), m[3], m[1] or ""))
            else:
                pending = (m[2].strip(), m[1] or "")
        elif rows and not re.fullmatch(DATE, line):
            r = rows[-1]
            if len(r.text) < 4001:
                rows[-1] = Row(r.sender, r.text + "\n" + line, r.stamp)
        if len(rows) > LIMIT:
            break
    return checked(rows)


def load(path: Path):
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("文件超过 8 MB，请按日期拆分。")
    data = path.read_bytes()
    try:
        text = data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("gb18030")
    return parse(text, path.suffix)


def timestamp(stamp):
    try:
        if re.fullmatch(r"\d{10}|\d{13}", stamp):
            seconds = int(stamp) / (1000 if len(stamp) == 13 else 1)
            return datetime.fromtimestamp(seconds).timestamp()
        return datetime.fromisoformat(stamp.replace("/", "-")).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def preview(rows, me, bot):
    if not me or not bot or me == bot:
        raise ValueError("请分别选择你的昵称和大肥鱼的昵称。")
    result = []
    for r in rows:
        text = r.text.strip()
        if (
            r.sender not in (me, bot)
            or not text
            or len(text) > 4000
            or memory.sensitive(text)
            or re.search(r"微信号|收款码|短信码|https?://|<msg|\x00|撤回了一条消息", text, re.IGNORECASE)
            or re.fullmatch(r"\[(图片|表情|语音|视频|文件|动画表情|转账)\]", text)
            or retrieval.BAN.search(text)
            or retrieval.FORGET.match(text)
        ):
            continue
        result.append(("user" if r.sender == me else "assistant", text, timestamp(r.stamp)))
    if all(r[2] is not None for r in result):
        result.sort(key=lambda x: x[2])
    return result


def candidates(rows):
    # 只取用户陈述。同一属性保留最后一个值，旧聊天不重演控制指令。
    latest = {}
    for i, (role, text, _) in enumerate(rows):
        if role == "user":
            extracted = memory.extract(text)
            # 未命中固定句式的日常经历仅供手动勾选，永不自动写入。
            if (
                not extracted
                and 4 <= len(text) <= 160
                and memory.norm(text)
                and not re.search(r"[?？]|忘记|撤回|删除|别记|不想记|清空|不要记|别保存|别存", text)
            ):
                extracted = [memory.fact("明确要求", text, 3)]
            for item in extracted:
                latest[item["subject"]] = (i, item)
    return list(latest.values())


def known(s):
    return {r["subject"] for r in s.rows("SELECT subject FROM memories")}


def batches(s):
    if not s.rows("SELECT 1 FROM sqlite_master WHERE type='table' AND name='wx_import'"):
        return []
    return s.rows("""SELECT i.cid,c.title,count(*) AS n FROM wx_import i JOIN conversations c
        ON c.id=i.cid GROUP BY i.cid ORDER BY i.cid DESC""")


def save(s, rows, chosen):
    if not rows:
        raise ValueError("没有可导入的消息。")
    now = s.now()
    with s.db:
        s.run("BEGIN IMMEDIATE")
        s.run("""CREATE TABLE IF NOT EXISTS wx_import(
            digest TEXT PRIMARY KEY, cid INTEGER NOT NULL REFERENCES conversations ON DELETE CASCADE,
            mid INTEGER UNIQUE REFERENCES messages ON DELETE CASCADE)""")
        title = "微信回忆 · " + datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M")
        cid = s.run("INSERT INTO conversations(title,updated) VALUES(?,?)", title, now).lastrowid
        ids = {}
        counts = {}
        for i, (role, text, stamp) in enumerate(rows):
            key = json.dumps([role, text, stamp], ensure_ascii=False)
            counts[key] = counts.get(key, 0) + 1
            digest = sha256((key + "#" + str(counts[key])).encode()).hexdigest()
            if s.rows("SELECT 1 FROM wx_import WHERE digest=?", digest):
                continue
            mid = s.add(cid, role, text, "微信导入", stamp if stamp is not None else now)
            s.run("UPDATE messages SET reusable=0 WHERE id=?", mid)
            s.run("INSERT INTO wx_import VALUES(?,?,?)", digest, cid, mid)
            ids[i] = mid
        if not ids:
            s.run("DELETE FROM conversations WHERE id=?", cid)
            return None, 0, 0
        s.run("UPDATE conversations SET updated=? WHERE id=?", now, cid)
        protected = known(s)
        added = 0
        for i, item in candidates(rows):
            if (
                not s.cfg["memory"]
                or i not in ids
                or item["subject"] in protected
                or item["subject"] not in chosen
            ):
                continue
            fid = memory.put(s, item, now, ids[i])
            s.run("UPDATE memories SET origin='微信导入' WHERE id=?", fid)
            if rows[i][2] is not None:
                s.run("UPDATE points SET event_time=? WHERE fact=?", rows[i][2], fid)
            added += 1
        return cid, len(ids), added


def undo(s, cid):
    # 仅删除本批消息及仍关联原消息的导入事实，保留后来在这个会话写的新内容。
    if not any(b["cid"] == cid for b in batches(s)):
        return
    with s.db:
        for f in s.rows(
            """SELECT m.id FROM memories m JOIN wx_import i
                ON i.mid=m.source_message_id WHERE i.cid=? AND m.origin='微信导入'""",
            cid,
        ):
            for p in s.rows("SELECT id FROM points WHERE fact=?", f["id"]):
                points.remove(s, p["id"], s.now())
            s.run("DELETE FROM memories WHERE id=?", f["id"])
        s.run("DELETE FROM messages WHERE id IN (SELECT mid FROM wx_import WHERE cid=?)", cid)
        s.run(
            "DELETE FROM conversations WHERE id=? AND NOT EXISTS(SELECT 1 FROM messages WHERE cid=?)",
            cid,
            cid,
        )
