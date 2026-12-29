"""话题、关联与注入预算。先检索，再把本轮事件写入。"""

import re
from math import exp

from core import memory, points
from core.strength import DAY, losses
from database import archive

GROUPS = {
    "车辆": (
        "轮子",
        "车轮",
        "轮胎",
        "轮毂",
        "电机",
        "刹车",
        "转向",
        "底盘",
        "马达",
        "小车",
        "汽车",
        "自行车",
        "赛车",
        "车",
    ),
    "调试": ("pid", "参数", "曲线", "振荡", "震荡", "调参", "超调"),
    "编程": ("python", "代码", "编译", "程序", "报错", "函数", "项目", "算法", "调试"),
    "数学": ("定积分", "积分", "高数", "数学", "导数", "微分", "极限"),
    "学习": ("考试", "作业", "复习", "成绩", "挂科", "期末", "比赛", "答辩"),
    "生活": ("摄影", "画画", "跑步", "图书馆", "猫咪", "小狗", "旅行", "运动", "咖啡", "牛奶"),
    "设备": ("电脑", "键盘", "手机", "屏幕", "电池", "耳机", "网络", "打印机"),
}
NOISE = memory.tokens(
    "今天昨天明天最近我在现在觉得自己已经真的非常有点特别问题后来那个什么时候终于还是一起感觉事情开心难过结果开始记住记得喜欢之前知道怎么这个遇到出来可以有了一个完成说过"
)
RECALL = re.compile(
    r"还记得|记不记得|记得我|回想|回忆|最开始|当时|以前|之前|原来|上次|那天|说过|讲过|曾经"
)
WRITE = re.compile(r"^(?:请|帮我|麻烦你)?(?:记住|记下|记得明天|记得要)")
CORRECT = re.compile("说反|说错了|更正|纠正|记错了|实际是|其实是")
FORGET = re.compile("^(?:请|帮我)?(?:忘掉|忘记|删除|清除|别再记住)[，, ：:]*")
BAN = re.compile("不要记住|别记住|不要记录|别记录|不要保存|不用记|别保存|别记了")
DIRECTION = re.compile("左边|右边|左侧|右侧|前面|后面|上边|下边")
ASK_SIDE = re.compile("哪边|哪一边|哪侧|左右|左边还是右边")
REPEAT = re.compile("又|再次|复发|重新")
DONE = re.compile(r"终于|解决了|修好|成功|搞定|通过了|调通|稳了|完成了|恢复正常|弄好了|能.{0,4}了")
TROUBLE = re.compile(
    "打滑|异常|失灵|卡死|崩溃|出问题|失败|不下来|故障|不行|停不了|振荡|坏了|困难|卡住|报错|没解决|没修好|还没|不能|没有成功"
)


def intent(text, a):
    if WRITE.search(text):
        return "记录"
    if a["intent"] == "回忆" or (
        RECALL.search(text)
        and (a["question"] or re.search("哪|什么|还记得|记不记得|如何|讲过|回想", text))
    ):
        return "回忆"
    return a["intent"]


def entities(text):
    t = text.casefold()
    return list(
        dict.fromkeys(w for words in GROUPS.values() for w in words if w in t and w != "车")
    )


def subject(text):
    for name, words in GROUPS.items():
        if any(w in text.casefold() for w in words):
            return name
    english = re.search(r"[a-zA-Z]{2,}\d*", text)
    if english:
        return english.group(0).lower()
    tokens = re.sub(
        "今天|昨天|最近|刚刚|一直|终于|这次|我在|我|遇到|感觉|很|特别|真的|正在|之前|开始", "", text
    )
    return memory.norm(tokens)[:5] or "日常"


def phase(text):
    if TROUBLE.search(text) and not re.search("终于.*(解决|能|成功|修好)", text):
        return "遇阻"
    if DONE.search(text):
        return "进展"
    return "未明"


def relation(text, p):
    """同类不等于同一件事。只共享大类可确认，不直接加强。"""
    body = p["summary"]
    a = memory.tokens(text) - NOISE
    b = memory.tokens(body) - NOISE
    common = a & b
    sim = len(common) / max(1, len(a | b))
    shared = set(entities(text)) & set(entities(body))
    if memory.norm(text) == memory.norm(body):
        return 1.0
    if shared:
        return min(
            1, 0.69 + 0.09 * len(shared) + 0.15 * sim + (0.06 if phase(text) != p["phase"] else 0)
        )
    if p["topic"] == subject(text) and p["topic"] not in (
        "生活",
        "日常",
        "学习",
        "设备",
        "数学",
        "编程",
    ):
        return 0.48 if not common else 0.68
    if len(common) >= 2:
        return min(0.94, 0.48 + sim)
    return sim if common and sim >= 0.45 else 0.0


def sufficient(text, body):
    if ASK_SIDE.search(text):
        return bool(DIRECTION.search(body))
    if re.search("怎么修|什么原因|怎么解决|如何解决", text):
        return bool(re.search("通过|换了|改了|因为|原因是", body))
    if re.search("最开始|当初|最初", text) and phase(body) == "进展":
        return False
    for claim in re.findall("一等奖|二等奖|三等奖|冠军|获奖|满分|第一名", text):
        if claim not in body:
            return False
    return True


def indexed(rows, budget):
    """常驻主题索引优先占位，剩余预算逐条填入明细。"""
    groups = {}
    for p in rows:
        groups.setdefault(p["topic"], []).append(p)
    result = "；".join(f"{k}×{len(v)}" for k, v in groups.items())
    if len(result) > budget:
        return f"共 {len(groups)} 类、{len(rows)} 项。按主题查询完整索引。", True, []
    included = []
    for p in rows:
        token = f"\n#{p['id']} {p['summary']}"
        if len(result) + len(token) <= budget:
            result += token
            included.append(p["id"])
    return result, len(rows) > len(included), included


def relevant(text, p, facts):
    if (
        re.search("怎么|讲讲|解释|求解|如何", text)
        and re.search("分步|先举例|先给例子|简短讲|分步骤|一步一步", p["summary"])
        and p["kind"] == "事实"
    ):
        return 0.8
    if p["fact"] and p["fact"] in facts:
        f = facts[p["fact"]]
        return memory.relevance(text, f)
    if (
        p["fact"]
        and p.get("topic") in ("喜欢", "不喜欢")
        and re.search("喜欢什么|爱喝什么|偏好", text)
    ):
        return 0.7
    if p["fact"] and (p.get("topic") == "基本信息" and re.search("名字|我叫|我是谁", text)):
        return 0.9
    return relation(text, p)


def record(p, q, score, level):
    return dict(
        id=p["id"],
        content=p["summary"],
        topic=p["topic"],
        kind=p["kind"],
        level=level,
        R=q,
        score=score,
        phase=p["phase"],
        chain=p["chain"] or p["id"],
    )


def retrieve(s, cid, text, now, source, mode):
    cfg = s.cfg
    facts = {r["id"]: r for r in s.live_facts()}
    live = s.rows(
        """SELECT * FROM points WHERE enabled=1 AND layer!='归档' AND trust!='待确认'
          AND NOT EXISTS(SELECT 1 FROM evidence WHERE point=points.id AND msg=?) ORDER BY recorded DESC,id DESC""",
        source,
    )
    permanent = [p for p in live if p["layer"] == "永久"]
    resident, compressed, covered = indexed(permanent, cfg["resident_budget"])
    items = []
    for p in live:
        q = relevant(text, p, facts)
        if q < (0.14 if p["fact"] else 0.42):
            continue
        if mode == "回忆" and not sufficient(text, p["summary"]):
            continue
        strength = losses(p, now, s.turn, cfg)["current"]
        age = max(0, (now - p["recorded"]) / DAY)
        score = (
            0.62 * q
            + 0.18 * strength / 100
            + 0.12 * exp(-age / 30)
            + 0.08 * (p["phase"] == "遇阻" and phase(text) == "进展")
        )
        if mode == "回忆" and p["kind"] == "概括":
            score -= 0.25
        if p["trust"] == "用户纠正":
            score += 0.3
        items.append(record(p, q, score, p["layer"]))
    items.sort(key=lambda r: r["score"], reverse=True)
    result = []
    seen = set()
    remaining = cfg["active_budget"]
    for item in items:
        evid = set(points.ids(s, item["id"]))
        if seen & evid:
            continue
        cost = 0 if item["id"] in covered else len(item["content"]) + 1
        if cost > remaining:
            continue
        result.append(item)
        remaining -= cost
        seen.update(evid)
        if len(result) >= cfg["top_k"]:
            break
    trace = ""
    if mode == "回忆" and not result:
        for m in reversed(s.history(cid, cfg["context"], source, True)):
            if m["role"] != "user" or re.search("[？?]|记得|吗$|什么|哪边", m["content"]):
                continue
            body = m["content"]
            if relation(
                text, dict(summary=body, topic=subject(body), phase=phase(body))
            ) >= 0.6 and sufficient(text, body):
                trace = body[:240]
                break
        if not trace:
            # 此处才读取独立文件。从不以当前问题自身作为证据。
            choices = []
            for p in archive.read(s):
                q = relevant(text, p, facts)
                if q >= 0.55 and sufficient(text, p["summary"]):
                    choices.append(record(p, q, q, "归档"))
            if choices:
                choices.sort(key=lambda x: (x["kind"] != "概括", x["score"]), reverse=True)
                if len(choices[0]["content"]) <= cfg["archive_budget"]:
                    result = choices[:1]
    related = "\n".join(
        r["content"] for r in result if r["level"] != "归档" and r["id"] not in covered
    )
    archived = "\n".join(r["content"] for r in result if r["level"] == "归档")
    return dict(
        resident=resident,
        compressed=compressed,
        covered=covered,
        related=related,
        archived=archived,
        trace=trace,
        hits=result,
        classes=len(set(p["topic"] for p in permanent)),
        total=len(permanent),
    )
