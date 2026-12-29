"""规则事实、冲突处理、集合检索。所有写入在调用者事务中完成。"""

import re
import unicodedata
from math import exp

from core import points

CATEGORIES = (
    "基本信息",
    "兴趣爱好",
    "喜欢",
    "不喜欢",
    "学习目标",
    "近期事件",
    "长期计划",
    "明确要求",
)
PRIVATE = re.compile(
    r"密码|口令|账户|账号|银行卡|验证码|身份证|手机号|密钥|私钥|护照|地址|住址|邮箱|信用卡|支付码|password|passcode|secret|api[\s_-]*key|token|sk-[\w-]{6,}|bearer |[\w.+-]+@[\w.-]+\.|(?:\d[\s-]*){6,}",
    re.I,
)
RULES = (
    (r"我(?:的名字是|叫)", "基本信息", "姓名", 5),
    (r"我(?:的爱好是|爱好|热爱)", "兴趣爱好", "爱好", 3),
    (r"我(?:现在|已经)?(?:不再喜欢|不喜欢|讨厌)", "不喜欢", "偏好", 4),
    (r"我(?:现在|很|最|更)?喜欢", "喜欢", "偏好", 4),
    (r"我(?:正在学习|在学习|在学|想学|的目标是)", "学习目标", "学习", 4),
    (r"我(?:打算|计划|准备)", "长期计划", "计划", 4),
    (r"(?:我今天|今天我|我最近|最近我|我昨天|昨天我)", "近期事件", "事件", 3),
)


def norm(text: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", unicodedata.normalize("NFKC", text).casefold())


def sensitive(text):
    return bool(PRIVATE.search(unicodedata.normalize("NFKC", text)))


def fact(category, content, importance, subject=None):
    if sensitive(content) or not norm(content) or len(content) > 160:
        raise ValueError("请填写不含敏感信息的简短事实（最多 160 字）。")
    return dict(
        category=category,
        content=content,
        subject=subject or category + ":" + norm(content),
        importance=importance,
    )


def extract(text: str) -> list:
    if sensitive(text) or re.search("忘记|不要记住|别记住|不要记录|别记录|不要保存", text):
        return []
    out = []
    text = re.sub(r"^(请记住|记住)[，,]", r"\1", text)
    for part in re.split("[，,。；;！!\n]", text):
        part = part.strip()
        if not part or re.search(r"[？?]|吗$|呢$|什么|是否|你这样|你这么|^如果|不确定|也许", part):
            continue
        plain = re.sub(r"^(?:请)?记住[：: ]*", "", part)
        explicit = plain != part
        if len(plain) > 160:
            continue
        for pattern, category, key, importance in RULES:
            match = re.match(pattern + r"(.+)", plain)
            if not match:
                continue
            value = match.group(1).strip()
            if key == "偏好":
                value = re.sub(r"(?:了|啦|呀|啊|呢)$", "", value)
                value = re.sub("^(?:喝|吃)", "", value)
            if not norm(value) or value in ("你", "这样", "这个", "那个"):
                break
            subject = key if key == "姓名" else key + ":" + norm(value)
            out.append(fact(category, plain, 5 if explicit else importance, subject))
            break
        else:
            if explicit and norm(plain):
                out.append(fact("明确要求", plain, 5))
    return out


def tokens(text: str) -> set:
    # 汉字按连续段切二元组。英文、数字混合串作为整体避免 PID 与 PIN 混淆。
    parts = re.findall(r"[一-鿿]+|[a-z0-9]+", unicodedata.normalize("NFKC", text).casefold())
    result = set()
    for part in parts:
        if len(part) == 1 or part.isascii():
            result.add(part)
        else:
            result.update(part[i : i + 2] for i in range(len(part) - 1))
    return result


def relevance(query, row):
    q = norm(query)
    c = norm(row["content"])
    if not q or not c:
        return 0.0
    if q == c:
        return 1.0
    if len(q) == 1:
        return 0.6 if q in c and q not in "我你是的" else 0.0
    a = tokens(query)
    b = tokens(row["content"])
    sim = len(a & b) / max(1, len(a | b))
    topic = row["subject"].partition(":")[2]
    if topic and topic in q:
        sim = max(sim, 0.85)
    if q in c:
        sim = max(sim, 0.75)
    if row["subject"] == "姓名" and re.search("我叫|名字|我是谁", q):
        sim = max(sim, 0.9)
    if row["category"] in ("喜欢", "不喜欢") and re.search("喜欢什么|爱喝什么|我的偏好", q):
        sim = max(sim, 0.65)
    elif "喜欢" in q and topic and topic not in q and row["category"] in ("喜欢", "不喜欢"):
        sim = 0
    if row["category"] == "学习目标" and re.search("学什么|目标是什么|学习什么", q):
        sim = max(sim, 0.7)
    return sim


def rank(rows, query, now, k=4):
    results = []
    for row in rows:
        if row["status"] != "有效":
            continue
        r = relevance(query, row)
        if r < 0.14:
            continue
        i = row["importance"] / 5
        t = exp(-max(0, now - row["updated_at"]) / (30 * 86400))
        results.append(
            dict(
                id=row["id"],
                content=row["content"],
                R=r,
                I=i,
                T=t,
                score=0.5 * r + 0.3 * i + 0.2 * t,
            )
        )
    return sorted(results, key=lambda item: (item["score"], item["id"]), reverse=True)[:k]


def isolate(s):
    # 保守截断所有旧上下文（包括模型复述和已缓存的命中），可在历史页查阅。
    s.run("UPDATE turns SET context='{}'")
    s.run("DELETE FROM fragments")
    s.run("UPDATE messages SET reusable=0,hits='[]' WHERE reusable=1 OR hits!='[]'")


def forget(s, ident=None):
    if ident is None:
        points.clear(s)
        s.run("DELETE FROM memories")
    else:
        for p in s.rows("SELECT id FROM points WHERE fact=?", ident):
            points.remove(s, p["id"], s.now())
        s.run("DELETE FROM memories WHERE id=?", ident)
    isolate(s)


def _put(s, item, now, source=None, edit=None):
    data = item.copy()
    if edit:
        previous = s.rows("SELECT * FROM memories WHERE id=?", edit)[0]
        if data["content"] == previous["content"] and data["category"] == previous["category"]:
            s.run(
                "UPDATE memories SET importance=?,updated_at=? WHERE id=?",
                data["importance"],
                now,
                edit,
            )
            return edit
        forget(s, edit)
    same = s.rows("SELECT * FROM memories WHERE subject=? AND status='有效'", data["subject"])
    if same and same[0]["content"] == data["content"] and same[0]["category"] == data["category"]:
        s.run(
            "UPDATE memories SET updated_at=?,importance=max(importance,?) WHERE id=?",
            now,
            data["importance"],
            same[0]["id"],
        )
        return same[0]["id"]
    if same:
        for p in s.rows("SELECT id FROM points WHERE fact=?", same[0]["id"]):
            points.remove(s, p["id"], now, keep_fact=True)
        s.run("UPDATE memories SET status='已替代' WHERE id=?", same[0]["id"])
        isolate(s)
        if source:
            s.run("UPDATE messages SET reusable=1 WHERE id=?", source)
    return s.run(
        """INSERT INTO memories(category,subject,content,importance,created_at,updated_at,status,source_message_id,origin)
        VALUES(?,?,?,?,?,?,'有效',?,?)""",
        data["category"],
        data["subject"],
        data["content"],
        data["importance"],
        now,
        now,
        source,
        "用户消息" if source else "手动",
    ).lastrowid


def put(s, item, now, source=None, edit=None, event=None, q=0):
    fid = _put(s, item, now, source, edit)
    points.sync_fact(s, fid, now, event, q)
    return fid


def manual(s, category, text, importance, now, edit=None):
    if category in ("喜欢", "不喜欢") and not text.startswith("我") and norm(text):
        text = "我" + category + text
    items = extract(text)
    if category in ("喜欢", "不喜欢") and any(
        r["category"] in ("喜欢", "不喜欢") and r["category"] != category for r in items
    ):
        raise ValueError("偏好分类与内容不一致，请核对喜欢或不喜欢。")
    item = next((r for r in items if r["category"] == category), None)
    if item:
        item["importance"] = importance
    else:
        subject = "偏好:" + norm(text) if category in ("喜欢", "不喜欢") else None
        item = fact(category, text, importance, subject)
    with s.db:
        return put(s, item, now, edit=edit)


def expire(s, now):
    if s.cfg["retention"] == "近期事件保留 30 天":
        for f in s.rows(
            "SELECT id FROM memories WHERE category='近期事件' AND updated_at<?", now - 2592000
        ):
            forget(s, f["id"])


def confirm_fact(s, item, now):
    if item["status"] != "有效":
        isolate(s)
        for p in s.rows(
            "SELECT p.id FROM points p JOIN memories m ON p.fact=m.id WHERE m.subject=?",
            item["subject"],
        ):
            points.remove(s, p["id"], now, keep_fact=True)
        s.run("UPDATE memories SET status='已替代' WHERE subject=?", item["subject"])
    s.run("UPDATE memories SET status='有效',updated_at=? WHERE id=?", now, item["id"])
    pid = points.sync_fact(s, item["id"], now)
    if pid:
        s.run("UPDATE points SET trust='用户确认',enabled=1,rev=rev+1 WHERE id=?", pid)
