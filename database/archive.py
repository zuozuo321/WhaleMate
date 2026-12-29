"""SQLite 是权威来源。JSONL 只在查档或重建时打开。"""

import json
import logging
import os
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile


def fingerprint(data):
    return sha256(data).hexdigest()


def write_file(path: Path, body: bytes):
    path.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(body)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def sync(s, force=False):
    if s.db.in_transaction:
        return False
    state = s.state
    if not force and state["synced"] == state["archive_rev"] and s.archive.exists():
        return True
    try:
        lines = []
        for row in s.rows("""SELECT id,summary,topic,event_time,recorded,kind,rev,phase,chain,fact FROM points
            WHERE layer='归档' AND enabled=1 AND trust!='待确认' ORDER BY id"""):
            row["sources"] = [
                r[0] for r in s.run("SELECT msg FROM evidence WHERE point=?", row["id"])
            ]
            row["version"] = state["archive_rev"]
            lines.append(json.dumps(row, ensure_ascii=False) + "\n")
        body = "".join(lines).encode()
        write_file(s.archive, body)
        s.run(
            "UPDATE space SET synced=?,fingerprint=? WHERE archive_rev=?",
            state["archive_rev"],
            fingerprint(body),
            state["archive_rev"],
        )
        s.db.commit()
        s.archive_error = False
        return True
    except (OSError, ValueError) as e:
        logging.warning("归档同步未完成 %s", type(e).__name__)
        s.archive_error = True
        return False


def read(s):
    if not s.cfg["memory"] or (s.db.in_transaction and s.state["synced"] != s.state["archive_rev"]):
        return []
    if not s.db.in_transaction and not sync(s):
        return []
    for attempt in range(2):
        try:
            s.archive_reads += 1
            data = s.archive.read_bytes()
            state = s.state
            if state["archive_rev"] != state["synced"] or fingerprint(data) != state["fingerprint"]:
                raise ValueError
            valid = {
                r[0]: r[1]
                for r in s.run(
                    "SELECT id,rev FROM points WHERE layer='归档' AND enabled=1 AND trust!='待确认'"
                )
            }
            rows = [json.loads(line) for line in data.decode().splitlines()]
            return [
                r
                for r in rows
                if valid.get(r["id"]) == r["rev"] and r["version"] == state["synced"]
            ]
        except (OSError, ValueError, KeyError):
            if attempt or not sync(s, True):
                break
    return []
