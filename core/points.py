"""记忆点及其证据。写操作由调用者开启同一 SQLite 事务。"""

import json
import math

from core.strength import DAY, clamp, day, factors, initial, layer, losses
from database.store import dump


def get(s, ident):
    rows = s.rows("SELECT * FROM points WHERE id=?", ident)
    return rows[0] if rows else None


def ids(s, ident):
    return [r[0] for r in s.run("SELECT msg FROM evidence WHERE point=? ORDER BY msg", ident)]


def attach(s, ident, sources):
    for msg in sources:
        s.run("INSERT OR IGNORE INTO evidence VALUES(?,?)", ident, msg)


def log(s, pid, key, reason, now, amount, total, detail, cause=None):
    s.run(
        """INSERT INTO changes(point,event,reason,at,turn,day,amount,total,detail,cause)
             VALUES(?,?,?,?,?,?,?,?,?,?)""",
        pid,
        key,
        reason,
        now,
        s.turn,
        day(now),
        amount,
        total,
        dump(detail),
        cause,
    )


def create(
    s,
    kind,
    summary,
    topic,
    sources,
    now,
    key,
    importance=3,
    event=None,
    q=0.0,
    phase="未明",
    trust="直接陈述",
    fact=None,
    entities=(),
    when=None,
    chain=None,
    original="",
):
    event = event or {}
    fields = factors(event, q, importance)
    value = initial(*fields.values())
    cur = s.run(
        """INSERT OR IGNORE INTO points(kind,summary,topic,event_time,recorded,phase,snapshot,
        importance,trust,strength,anchor,u,layer,fact,unique_key,entities,chain,original)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        kind,
        summary[:300],
        topic,
        when if when is not None else now,
        now,
        phase,
        dump(event),
        importance,
        trust,
        value,
        now,
        s.turn,
        layer(value),
        fact,
        key,
        dump(list(entities)),
        chain,
        original,
    )
    if not cur.rowcount:
        return None
    pid = cur.lastrowid
    attach(s, pid, sources)
    if layer(value) == "归档":
        quarantine(s, pid)
    log(s, pid, "birth", "编码", now, value, value, fields)
    return pid


def settle(s, ident, key, reason, amount, now, cause=None):
    """同一来源仅结算一次。每日上限按实际入账计算。"""
    p = get(s, ident)
    if (
        not p
        or not p["enabled"]
        or s.rows("SELECT 1 FROM changes WHERE point=? AND event=?", ident, key)
    ):
        return 0.0
    now = max(p["anchor"], now)
    if reason in ("关联", "漫游"):
        limit = 16 if reason == "关联" else 3
        used = s.run(
            "SELECT coalesce(sum(abs(amount)),0) FROM changes WHERE point=? AND reason=? AND day=?",
            ident,
            reason,
            day(now),
        ).fetchone()[0]
        amount = math.copysign(min(abs(amount), max(0, limit - used)), amount)
    detail = losses(p, now, s.turn, s.cfg)
    value = clamp(detail["current"] + amount)
    paid = value - detail["current"]
    new = layer(value, p["layer"], p["lock"], p["trust"] not in ("待确认", "失效"))
    lock = "自动" if new == "永久" and not p["lock"] else p["lock"]
    s.run(
        "UPDATE points SET strength=?,anchor=?,u=?,layer=?,lock=?,rev=rev+1 WHERE id=?",
        value,
        now,
        s.turn,
        new,
        lock,
        ident,
    )
    if new == "归档" and p["layer"] != "归档":
        quarantine(s, ident)
    log(s, ident, key, reason, now, paid, value, detail, cause)
    return paid


def connect(s, old, new, q, now, key, reason="关联"):
    if old == new or q < 0.6 or set(ids(s, old)) & set(ids(s, new)):
        return 0
    edge = s.run("INSERT OR IGNORE INTO links VALUES(?,?,?,?)", old, new, reason, q)
    if edge.rowcount:
        return settle(s, old, key, reason, 8 * q if reason == "关联" else 1.5, now, new)
    return 0


def discard_dependents(s, id_, now):
    # 删除证据时撤回其带来的增强。将当时实际增加量衰减至现在。
    from core.strength import decay

    for row in s.rows("SELECT * FROM changes WHERE cause=? AND amount>0", id_):
        delta = decay(
            row["amount"],
            (now - row["at"]) / DAY,
            s.turn - row["turn"],
            s.cfg["half_days"],
            s.cfg["half_turns"],
        )
        settle(s, row["point"], "undo:" + str(row["id"]), "撤回依据", -delta, now)
    s.run("UPDATE changes SET cause=NULL WHERE cause=?", id_)
    for r in s.rows("SELECT child FROM links WHERE parent=? AND relation='依据'", id_):
        remove(s, r["child"], now)
    for table in ("reviews", "mood_feedback"):
        for row in s.rows("SELECT id,sources FROM " + table):
            if id_ in json.loads(row["sources"]):
                s.run("DELETE FROM " + table + " WHERE id=?", row["id"])
    s.run("DELETE FROM links WHERE child=? OR parent=?", id_, id_)
    s.run(
        "UPDATE points SET result='',rev=rev+1 WHERE result!='' AND id NOT IN (SELECT parent FROM links WHERE relation='依据')"
    )


def remove(s, ident, now, keep_fact=False):
    p = get(s, ident)
    if not p:
        return
    # 删除更正后的事实时，连同不可再引用的旧版本一起清理。
    parents = s.rows("SELECT parent FROM links WHERE child=? AND relation='更正'", ident)
    quarantine(s, ident)
    discard_dependents(s, ident, now)
    s.run("DELETE FROM points WHERE id=?", ident)
    for old in parents:
        remove(s, old["parent"], now)
    if p["fact"] and not keep_fact:
        s.run("DELETE FROM memories WHERE id=?", p["fact"])


def clear(s):
    for t in ("points", "fragments", "sessions_v2", "reviews", "mood_feedback", "suppression"):
        s.run("DELETE FROM " + t)


def quarantine(s, pid):
    """隔离证据和实际受影响的回复，不清除无关会话。"""
    s.run(
        """UPDATE messages SET reusable=0 WHERE id IN (SELECT msg FROM evidence WHERE point=?)
        OR parent IN (SELECT msg FROM evidence WHERE point=?)""",
        pid,
        pid,
    )
    for row in s.rows("SELECT source,context FROM turns WHERE context!='{}'"):
        pack = json.loads(row["context"])
        if (
            pid in pack.get("covered", [])
            or any(h["id"] == pid for h in pack.get("hits", []))
            or pack.get("trace")
        ):
            s.run(
                "UPDATE messages SET reusable=0,hits='[]' WHERE parent=? OR id=?",
                row["source"],
                row["source"],
            )
            s.run("UPDATE turns SET context='{}' WHERE source=?", row["source"])


def expire_layers(s, now):
    """只检查分数元数据，不为日常聊天加载归档正文。"""
    for p in s.rows("SELECT id,anchor,strength,u FROM points WHERE layer='活跃' AND enabled=1"):
        if losses(p, now, s.turn, s.cfg)["current"] < 25:
            quarantine(s, p["id"])
            # 归档不撤销已经发生的关联。保留入边，防止先归档的概括脱离其原始证据。
            for link in s.rows(
                "SELECT child FROM links WHERE parent=? AND relation='依据'", p["id"]
            ):
                remove(s, link["child"], now)
            for note in s.rows("SELECT id,sources,signature FROM reviews"):
                if p["id"] in json.loads(note["sources"]):
                    s.run("INSERT OR IGNORE INTO suppression VALUES(?)", note["signature"])
                    s.run("DELETE FROM reviews WHERE id=?", note["id"])
            s.run("UPDATE points SET layer='归档',rev=rev+1 WHERE id=?", p["id"])


def action(s, ident, cmd, text=None):
    from core.memory import isolate, sensitive

    now = s.now()
    with s.db:
        p = get(s, ident)
        if not p:
            return
        if cmd in ("删除", "驳回"):
            if p["kind"] in ("概括", "假设"):
                for note in s.rows("SELECT * FROM reviews"):
                    if ident in json.loads(note["created"]):
                        s.run("INSERT OR IGNORE INTO suppression VALUES(?)", note["signature"])
                        s.run("DELETE FROM reviews WHERE id=?", note["id"])
            if cmd == "驳回":
                s.run("INSERT OR IGNORE INTO suppression VALUES(?)", p["unique_key"])
            remove(s, ident, now)
            isolate(s)
            return
        if cmd == "禁用":
            discard_dependents(s, ident, now)
            s.run("UPDATE points SET enabled=0,rev=rev+1 WHERE id=?", ident)
            isolate(s)
            return
        if cmd == "启用":
            s.run("UPDATE points SET enabled=1,rev=rev+1 WHERE id=?", ident)
            return
        if cmd == "编辑":
            if not text or len(text) > 160 or sensitive(text):
                raise ValueError("请输入 1 到 160 字的非敏感内容。")
            if p["fact"]:
                raise ValueError("请在精确事实页编辑并校对类别。")
            discard_dependents(s, ident, now)
            s.run(
                "UPDATE points SET summary=?,original='',trust='用户编辑',kind='经历',rev=rev+1 WHERE id=?",
                text,
                ident,
            )
            isolate(s)
        if cmd == "确认":
            if p["trust"] == "用户确认":
                return
            if p["trust"] == "待确认":
                if p["fact"]:
                    s.run(
                        "UPDATE memories SET status='有效',origin='手动确认' WHERE id=?", p["fact"]
                    )
                s.run(
                    "UPDATE points SET trust='用户确认',kind='事实',summary=replace(summary,'可能希望','希望'),rev=rev+1 WHERE id=?",
                    ident,
                )

            s.run("UPDATE points SET trust='用户确认' WHERE id=?", ident)
        if cmd == "置顶" and p["trust"] == "待确认":
            raise ValueError("先核实依据，待确认的假设不能设为永久。")
        if cmd in ("置顶", "取消永久"):
            s.run("UPDATE points SET lock=? WHERE id=?", "置顶" if cmd == "置顶" else "撤销", ident)
        value = losses(p, now, s.turn, s.cfg)["current"]
        delta = max(0, 32 - value) if cmd == "恢复" else (6 if cmd == "确认" else 0)
        settle(s, ident, cmd + str(p["rev"]), cmd, delta, now)


def import_facts(s):
    """只迁移精确事实，不扫描历史文本。无证据的旧提取物进入待确认。"""
    for f in s.rows("SELECT * FROM memories WHERE status='有效'"):
        sync_fact(s, f["id"], f["updated_at"] or s.now())


def sync_fact(s, fid, now, event=None, q=0):
    f = s.rows("SELECT * FROM memories WHERE id=?", fid)[0]
    if f["status"] != "有效":
        return
    existing = s.rows("SELECT id FROM points WHERE fact=?", fid)
    if existing:
        pid = existing[0]["id"]
        prior = get(s, pid)
        if prior["importance"] != f["importance"]:
            delta = 6 * (f["importance"] - prior["importance"])
            settle(s, pid, "importance:" + str(prior["rev"]), "调整重要度", delta, now)
            s.run("UPDATE points SET importance=?,rev=rev+1 WHERE fact=?", f["importance"], fid)
        return existing[0]["id"]
    msg = f["source_message_id"]
    trust = "待确认" if not msg and f["origin"] == "用户消息" else "直接陈述"
    return create(
        s,
        "事实",
        f["content"],
        f["category"],
        [msg] if msg else [],
        now,
        "fact:" + str(fid),
        f["importance"],
        event,
        q,
        trust=trust,
        fact=fid,
    )


def lose_sources(s, cid):
    """在 SQLite 把来源置空前撤回依赖，保留 V1 事实供用户核对。"""
    for p in s.rows(
        """SELECT DISTINCT p.id,p.fact,p.trust FROM points p JOIN evidence e ON p.id=e.point
        JOIN messages m ON e.msg=m.id WHERE (? IS NULL OR m.cid=?)""",
        cid,
        cid,
    ):
        if p["fact"]:
            discard_dependents(s, p["id"], s.now())
            s.run(
                "UPDATE points SET trust='待确认',lock='',layer='活跃',rev=rev+1 WHERE id=?",
                p["id"],
            )
        else:
            remove(s, p["id"], s.now())
    s.run("DELETE FROM fragments WHERE ? IS NULL OR cid=?", cid, cid)
