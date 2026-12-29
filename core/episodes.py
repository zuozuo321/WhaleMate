"""用户输入是唯一自动编码来源。片段保存消息编号，不把助手建议混进经历。"""

import json
import re
from hashlib import sha256

from core import memory, points
from core.retrieval import (
    BAN,
    CORRECT,
    DIRECTION,
    FORGET,
    WRITE,
    entities,
    phase,
    relation,
    retrieve,
    subject,
)
from core.strength import DAY
from database.store import dump


def signature(text):
    return sha256(memory.norm(text).encode()).hexdigest()


def event_time(text, now):
    return now - (2 if "前天" in text else 1 if "昨天" in text and "终于" not in text else 0) * DAY


def focus(s, cid, pid=None):
    if pid:
        s.run("INSERT OR REPLACE INTO sessions_v2 VALUES(?,?)", cid, pid)
    found = s.rows(
        """SELECT p.id,p.topic,p.chain,p.fact FROM points p JOIN sessions_v2 v ON v.focus=p.id
            WHERE cid=? AND enabled=1""",
        cid,
    )
    return found[0] if found else None


def erase(s, cid, text, now):
    obj = memory.norm(FORGET.sub("", text))
    target = focus(s, cid)
    if obj not in ("这件事", "这件事情", "这事", "这段经历", "那件事", "它", "这条", "刚才的事"):
        target = None
        if len(obj) >= 2:
            found = s.rows(
                """SELECT id,topic,chain,fact FROM points WHERE enabled=1
                    AND (instr(summary,?)>0 OR topic=?)""",
                obj,
                obj,
            )
            roots = {r["chain"] or r["id"] for r in found if not r["fact"]}
            if len(roots) + sum(bool(r["fact"]) for r in found) == 1 and found:
                target = found[0]
    if not target:
        return "没有唯一对应的经历，请在记忆中心选中要删除的条目。"
    if target["fact"]:
        f = s.rows("SELECT subject FROM memories WHERE id=?", target["fact"])[0]
        for r in s.rows("SELECT id FROM memories WHERE subject=?", f["subject"]):
            memory.forget(s, r["id"])
    else:
        root = target["chain"] or target["id"]
        for r in s.rows("SELECT id FROM points WHERE id=? OR chain=?", root, root):
            points.remove(s, r["id"], now)
    memory.isolate(s)
    return "已移除这件事、相关概括和旧引用。本机聊天历史仍可查看。"


def correct(s, cid, text, source, event, now):
    target = focus(s, cid)
    if not target:
        return "我还不能确定你指哪件事。请补充对象，或在记忆中心直接修改。"
    pid = target["id"]
    p = points.get(s, pid)
    new = DIRECTION.search(text)
    old = DIRECTION.search(p["summary"])
    value = re.split("实际是|其实是|更正为|应该是|是|[，,]", text)[-1].strip("。！ ")
    if new and old:
        updated = p["summary"].replace(old[0], new[0])
    elif value and len(value) < 100:
        updated = value
    else:
        return "请告诉我需要改成什么。"
    root = p["chain"] or pid
    for r in s.rows("SELECT id FROM points WHERE chain=? OR id=?", root, root):
        points.discard_dependents(s, r["id"], now)
    original_subject = None
    if p["fact"]:
        original_subject = s.rows("SELECT * FROM memories WHERE id=?", p["fact"])[0]
        memory.forget(s, p["fact"])
    else:
        s.run("UPDATE points SET enabled=0,trust='已更正',rev=rev+1 WHERE id=?", pid)
    memory.isolate(s)
    if original_subject:
        prior = original_subject
        if prior["subject"] == "姓名":
            updated = "我叫" + value.removeprefix("我叫")
        items = memory.extract(updated)
        item = items[0] if items else memory.fact(prior["category"], updated, 5, prior["subject"])
        fid = memory.put(s, item, now, source, event=event)
        new_id = s.run("SELECT id FROM points WHERE fact=?", fid).fetchone()[0]
        s.run("UPDATE points SET trust='用户纠正' WHERE id=?", new_id)
        focus(s, cid, new_id)
        return "已按你的更正更新这条事实。"
    new_id = points.create(
        s,
        "经历",
        updated,
        p["topic"],
        [source],
        now,
        "fix:" + str(source),
        5,
        event,
        phase=p["phase"],
        trust="用户纠正",
        when=p["event_time"],
        chain=root,
        entities=entities(updated),
    )
    if not p["fact"]:
        s.run("INSERT INTO links VALUES(?,?,'更正',1)", pid, new_id)
    focus(s, cid, new_id)
    return "已更正为" + (new[0] if new else value) + "。当时的说法和更正后的情况已分开。"


def compress(texts):
    # 保留起点、过程中的最后一个变化和结局，最多三句。
    clean = list(dict.fromkeys(t.strip(" 。！？\n")[:86] for t in texts if t.strip()))
    if len(clean) > 3:
        clean = [clean[0], clean[-2], clean[-1]]
    return "。".join(clean)[:270]


def worth(text, a):
    return (
        len(memory.norm(text)) >= 4
        and not a["question"]
        and not re.search("^(你好|早上好|晚上好|谢谢|晚安|再见|哈哈|换个话题)", text)
        and (
            phase(text) != "未明"
            or a["feeling"] in ("积极", "困扰")
            or entities(text)
            or re.search(
                "我.{0,8}(做|去|参加|试|遇|发现|开始|拿|调|修|买|写|学|练|去了)|今天|昨天|后来|结果",
                text,
            )
        )
    )


def encode(s, cid, ids, now):
    source = ids[0]
    text = s.message(source)
    event = json.loads(
        s.run("SELECT detail FROM emotion_history WHERE source=?", source).fetchone()[0]
    )
    if s.rows("SELECT point FROM evidence WHERE msg=?", source):
        return
    texts = [s.message(i) for i in ids]
    summary = compress(texts)
    topic = subject(text)
    stage = phase(texts[-1])
    if stage == "未明":
        stage = phase(text)
    if s.rows("SELECT 1 FROM points WHERE layer!='归档' AND summary=? AND enabled=1", summary):
        return
    matches = []
    for old in s.rows(
        "SELECT * FROM points WHERE enabled=1 AND layer!='归档' AND kind IN ('经历','原话') AND trust!='待确认'"
    ):
        q = relation(summary, old)
        if q >= 0.6 and old["summary"] != summary and not set(ids) & set(points.ids(s, old["id"])):
            matches.append((q, old))
    q, old = max(matches, key=lambda x: (x[0], x[1]["recorded"]), default=(0, None))
    when = s.run("SELECT created FROM messages WHERE id=?", source).fetchone()[0]
    kind = "原话" if len(ids) == 1 and stage == "未明" and len(text) < 160 else "经历"
    pid = points.create(
        s,
        kind,
        summary,
        topic,
        ids,
        when,
        "episode:" + str(source),
        4 if stage == "进展" else 3,
        event,
        q,
        stage,
        entities=entities(summary),
        when=event_time(text, when),
        chain=(old["chain"] or old["id"]) if old else None,
        original=text if kind == "原话" else "",
    )
    if pid:
        if old:
            points.connect(s, old["id"], pid, q, now, "input:" + str(source))
        focus(s, cid, pid)
    return pid


def close_fragment(s, f, now):
    sources = json.loads(f["ids"])
    pid = f["point"]
    if pid and len(sources) > 1:
        p = points.get(s, pid)
        if p and p["enabled"] and p["layer"] != "归档":
            texts = [s.message(i) for i in sources]
            points.discard_dependents(s, pid, now)
            points.attach(s, pid, sources)
            s.run(
                """UPDATE points SET summary=?,kind='经历',phase=?,rev=rev+1 WHERE id=?""",
                compress(texts),
                phase(texts[-1]) if phase(texts[-1]) != "未明" else p["phase"],
                pid,
            )
    elif not pid:
        encode(s, f["cid"], sources, now)
    s.run("DELETE FROM fragments WHERE cid=?", f["cid"])


def flush(s, now):
    for f in s.rows("SELECT * FROM fragments WHERE last<=?", now - 900):
        close_fragment(s, f, now)


def capture(s, cid, text, source, now, event):
    rows = s.rows("SELECT * FROM fragments WHERE cid=?", cid)
    topic = subject(text)
    a = event["analysis"]
    f = rows[0] if rows else None
    if (
        f
        and f["topic"] != topic
        and not re.search("^(又|然后|接着|后来|结果|我又|试了|改了|还是|终于)", text)
    ):
        close_fragment(s, f, now)
        f = None
    if not worth(text, a) and not (
        f and re.match("然后|接着|后来|结果|我又|试了|改了|还是|终于", text)
    ):
        return
    ids = json.loads(f["ids"]) if f else []
    if any(s.message(i) == text for i in ids):
        return
    if phase(text) == "进展" and f and f["point"]:
        close_fragment(s, f, now)
        ids = []
        f = None
    ids.append(source)
    pid = f["point"] if f else None
    if not pid and (phase(text) != "未明" or a["feeling"] in ("积极", "困扰")):
        pid = encode(s, cid, ids, now)
    s.run(
        "INSERT OR REPLACE INTO fragments VALUES(?,?,?,?,?)",
        cid,
        f["topic"] if f else topic,
        dump(ids),
        now,
        pid,
    )
    if len(ids) >= 8 or phase(text) == "进展":
        close_fragment(s, s.rows("SELECT * FROM fragments WHERE cid=?", cid)[0], now)


def prepare(s, cid, text, source, event, now, retry, pack, mode):
    result = dict(facts=[], notice="", saved="", pack=pack, mode=mode)
    if not s.cfg["memory"]:
        if BAN.search(text) or FORGET.match(text) or WRITE.search(text):
            result["notice"] = "记忆已关闭。你仍可在记忆中心管理已有条目。"
            memory.isolate(s)
        return result
    if retry:
        result["facts"] = pack.get("hits", [])
        return result
    if BAN.search(text) or FORGET.match(text) or CORRECT.search(text):
        if BAN.search(text):
            result["notice"] = "这句话不会进入记忆。"
        elif FORGET.match(text):
            result["notice"] = erase(s, cid, text, now)
        else:
            result["notice"] = correct(s, cid, text, source, event, now)
        memory.isolate(s)
        return result
    hits = pack.get("hits", [])
    result["facts"] = hits
    if hits:
        h = hits[0]
        target = h["id"]
        if h["kind"] == "概括":
            origin = s.rows(
                """SELECT p.id FROM points p JOIN links l ON p.id=l.parent WHERE l.child=? AND l.relation='依据'
                AND p.enabled=1 AND p.layer!='归档' ORDER BY p.event_time""",
                target,
            )
            if origin:
                target = origin[0]["id"]
        focus(s, cid, target)
        if mode == "回忆":
            prev = s.rows(
                "SELECT at FROM changes WHERE point=? AND event LIKE ? ORDER BY id DESC LIMIT 1",
                h["id"],
                "ask:" + signature(text) + ":%",
            )
            if not prev or now - prev[0]["at"] >= 86400:
                from core.review import feedback

                feedback(
                    s,
                    "recall:" + str(source),
                    [h["id"]],
                    now,
                    1 if h["phase"] == "进展" else 0,
                    0.6 if h["phase"] == "遇阻" else 0,
                )
                points.settle(
                    s, h["id"], "ask:" + signature(text) + ":" + str(source), "主动回忆", 6, now
                )
            if re.search("当时|最开始|原来|当初", text):
                prior = s.rows(
                    """SELECT summary FROM links JOIN points ON parent=points.id
                    WHERE child=? AND relation='更正' AND points.trust='已更正'""",
                    h["id"],
                )
                if prior:
                    pack["trace"] = (
                        "当时的描述为" + prior[0]["summary"] + "。后来更正为" + h["content"]
                    )
        for hit in hits:
            s.run(
                """UPDATE memories SET access_count=access_count+1,last_accessed_at=?
                WHERE id=(SELECT fact FROM points WHERE id=?)""",
                now,
                hit["id"],
            )
    if (
        mode != "回忆"
        and hits
        and re.search("确实是|没错|确认是|补充一下", text)
        and hits[0]["R"] >= 0.6
    ):
        points.settle(s, hits[0]["id"], "input:" + str(source), "主动回忆", 6, now)
    if mode != "回忆" and not event["analysis"]["question"]:
        facts = memory.extract(re.sub("^帮我记得", "请记住", text))
        if phase(text) != "未明" or event["analysis"]["feeling"] == "困扰":
            facts = [f for f in facts if f["category"] != "近期事件"]
        if facts:
            for item in facts:
                fid = memory.put(s, item, now, source, event=event)
                p = s.rows("SELECT id FROM points WHERE fact=?", fid)[0]
                focus(s, cid, p["id"])
                result["saved"] = item["content"]
            # 更正偏好时旧的检索结果和常驻摘要不应继续传入。
            fresh = retrieve(s, cid, text, now, source, "记录")
            pack.update(fresh)
            result["facts"] = fresh.get("hits", [])
        else:
            capture(s, cid, text, source, now, event)
    s.run("UPDATE turns SET context=? WHERE source=?", dump(pack), source)
    s.run("UPDATE messages SET hits=? WHERE id=?", dump(result["facts"]), source)
    return result
