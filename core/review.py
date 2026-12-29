"""一次本地回顾分成主线程快照、纯分析、主线程校验提交。"""

import random
from itertools import combinations

from core import emotion, points
from core.episodes import signature
from core.retrieval import relation
from core.strength import day
from database.store import dump


def allowed(s, now, automatic=True):
    if not s.cfg["memory"]:
        return False
    if not automatic:
        return True
    if not s.cfg["auto_review"]:
        return False
    last = s.run("SELECT max(at) FROM review_slots WHERE automatic=1").fetchone()[0]
    n = s.run("SELECT count(*) FROM review_slots WHERE day=? AND automatic=1", day(now)).fetchone()[
        0
    ]
    return n < 3 and (last is None or now - last >= 60 * s.cfg["review_minutes"])


def snapshot(s, automatic=False):
    now = s.now()
    if not allowed(s, now, automatic):
        return None
    with s.db:
        s.maintain()
        if automatic:
            s.run("INSERT INTO review_slots(at,day,automatic) VALUES(?,?,1)", now, day(now))
    rows = s.rows("""SELECT id,rev,kind,topic,summary,event_time,phase,recorded,chain,trust
        FROM points WHERE enabled AND layer='活跃' AND kind IN ('原话','经历')
        AND trust NOT IN ('待确认','失效') ORDER BY recorded DESC LIMIT 96""")
    for p in rows:
        p["sources"] = points.ids(s, p["id"])
    return dict(
        at=now,
        space=id(s),
        revision=s.state["revision"],
        auto=automatic,
        rows=rows,
        blocked={r[0] for r in s.run("SELECT signature FROM suppression")},
        seen={r[0] for r in s.run("SELECT signature FROM reviews")},
        mood=emotion.current(s, now)["mood_value"],
    )


def analyze(snap, stop=None, seed=None):
    """只遍历直接证据。上限六个点、两跳。签名不使用会随记忆度变化的修订号。"""
    rows = snap["rows"]
    rng = random.Random(seed)
    priority = lambda p: (
        (1 if p["phase"] == "进展" else 0.5 if p["phase"] == "遇阻" else 0)
        + rng.random()
        + (0.15 if snap["mood"] < 60 and p["phase"] == "进展" else 0)
    )
    processed = set()
    for start in sorted(rows, key=priority, reverse=True):
        if stop and stop.is_set():
            return None
        if start["id"] in processed:
            continue
        group = [start]
        front = [start]
        for _ in range(2):
            following = []
            for p in rows:
                if p in group or len(group) >= 6 or not p["sources"]:
                    continue
                if any(
                    set(p["sources"]) & set(g["sources"]) or p["summary"] == g["summary"]
                    for g in group
                ):
                    continue
                if any(relation(p["summary"], g) >= 0.6 for g in front):
                    following.append(p)
                    group.append(p)
            front = following
        processed.update(r["id"] for r in group)
        if len(group) < 2:
            continue
        group.sort(key=lambda p: (p["event_time"], p["id"]))
        pairs = [
            (a, b)
            for a, b in combinations(group, 2)
            if a["phase"] == "遇阻" and b["phase"] == "进展"
        ]
        topic = start["topic"]
        kind = "先遇阻后进展" if pairs else "同一主题的补充"
        key = signature(kind + dump([(p["id"], p["sources"], p["summary"]) for p in group]))
        if key in snap["seen"] or key in snap["blocked"]:
            continue
        if pairs:
            a, b = pairs[-1]
            summary = f"{topic}方面，先遇到困难（{a['summary'][:55]}），后来有进展（{b['summary'][:55]}）。"
            unknown = "尚不能确定具体原因。"
            hypothesis = "遇到" + topic + "问题时，用户可能希望先梳理现象再讨论解决办法。"
        else:
            summary = f"{topic}有几次记录，早先提到{group[0]['summary'][:48]}，后来提到{group[-1]['summary'][:48]}。"
            unknown = "时间相近不能证明存在因果关系。"
            hypothesis = ""
        return dict(
            signature=key,
            group=group,
            topic=topic,
            summary=summary,
            kind=kind,
            unknown=unknown,
            hypothesis=hypothesis,
            delta=1.5 if pairs else 0,
            attention=1 if group[-1]["phase"] == "遇阻" else 0,
        )
    return None


def feedback(s, event, sources, now, delta, attention=0):
    if not delta and not attention:
        return 0
    used = s.run(
        "SELECT coalesce(sum(abs(delta)),0) FROM mood_feedback WHERE day=?", day(now)
    ).fetchone()[0]
    available = max(0, min(2, 4 - used))
    delta = min(available, max(-available, delta))
    row = s.run(
        "INSERT OR IGNORE INTO mood_feedback(at,day,delta,attention,sources,event) VALUES(?,?,?,?,?,?)",
        now,
        day(now),
        delta,
        attention,
        dump(sources),
        event,
    )
    return delta if row.rowcount else 0.0


def commit(s, snap, plan):
    if (
        not plan
        or id(s) != snap["space"]
        or not s.cfg["memory"]
        or (snap["auto"] and not s.cfg["auto_review"])
    ):
        return None
    now = s.now()
    if now - snap["at"] > 120:
        return None
    with s.db:
        s.run("UPDATE space SET revision=revision WHERE id=1")
        if s.state["revision"] != snap["revision"] or s.rows(
            "SELECT 1 FROM reviews WHERE signature=?", plan["signature"]
        ):
            return None
        group = plan["group"]
        for p in group:
            if not s.rows(
                "SELECT 1 FROM points WHERE id=? AND rev=? AND enabled AND layer='活跃'",
                p["id"],
                p["rev"],
            ):
                return None
        raw = [p["id"] for p in group]
        sources = sorted({i for p in group for i in p["sources"]})
        topic = plan["topic"]
        key = plan["signature"]
        # 新概括替代同一组依据的旧概括，独立原始证据继续有效。
        for old in s.rows("SELECT id FROM points WHERE kind IN ('概括','假设') AND topic=?", topic):
            parents = {
                r[0]
                for r in s.run(
                    "SELECT parent FROM links WHERE child=? AND relation='依据'", old["id"]
                )
            }
            if parents and parents.issubset(raw):
                s.run("UPDATE points SET enabled=0,rev=rev+1 WHERE id=?", old["id"])
        created = []
        for kind, text, trust in [
            ("概括", plan["summary"], "多条证据"),
            ("假设", plan["hypothesis"], "待确认"),
        ]:
            if not text or key + kind in snap["blocked"]:
                continue
            pid = points.create(
                s,
                kind,
                text,
                topic,
                sources,
                now,
                key + kind,
                4,
                trust=trust,
                phase=group[-1]["phase"],
                chain=group[0]["chain"] or raw[0],
            )
            if pid:
                created.append(pid)
                for parent in raw:
                    s.run("INSERT INTO links VALUES(?,?,'依据',1)", parent, pid)
        changes = {}
        # 同一对直接证据仅使用一次，不让概括产生新的加分循环。
        for left, right in combinations(group, 2):
            a, b = left["id"], right["id"]
            if relation(left["summary"], right) < 0.6:
                continue
            if not s.rows(
                "SELECT 1 FROM links WHERE parent=? AND child=? AND relation='整理'", a, b
            ) and not s.rows(
                "SELECT 1 FROM links WHERE parent=? AND child=? AND relation='关联'", a, b
            ):
                s.run("INSERT INTO links VALUES(?,?,'整理',1)", a, b)
                paid = points.settle(s, a, "review:" + str(b), "漫游", 1.5, now, b)
                changes[a] = changes.get(a, 0) + paid
        if plan["delta"]:
            for p in group:
                if p["phase"] == "遇阻":
                    s.run(
                        "UPDATE points SET result='后续有进展，因果未核实',rev=rev+1 WHERE id=?",
                        p["id"],
                    )
        delta = feedback(s, "review:" + key, raw, now, plan["delta"], plan["attention"])
        note = plan["kind"] + "。" + plan["summary"] + plan["unknown"]
        s.run(
            """INSERT INTO reviews(signature,at,day,automatic,sources,created,note,mood,attention,changes)
            VALUES(?,?,?,?,?,?,?,?,?,?)""",
            key,
            now,
            day(now),
            snap["auto"],
            dump(raw),
            dump(created),
            note,
            delta,
            plan["attention"],
            dump(changes),
        )
        return note
