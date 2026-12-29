"""本地、确定性的用户表达分析与角色状态机。时间均为 Unix 秒。"""

import json
import re
from math import exp

from app.paths import config
from core.strength import background, day, residual
from database.store import dump

WORDS = {w: k for k, group in config("emotion_words").items() for w in group.split()}
MATCH = re.compile("|".join(sorted(WORDS, key=len, reverse=True)))
NEG = re.compile(r"并非|不是|没有|没|不|无|未|别")
DEG = {
    "非常": 1.5,
    "特别": 1.5,
    "超级": 1.6,
    "太": 1.4,
    "很": 1.25,
    "一点也": 1.2,
    "有点": 0.6,
    "稍微": 0.6,
    "略微": 0.6,
    "极其": 1.6,
}
MOD = re.compile("|".join(DEG))
LABELS = {
    "NEUTRAL": ("平静", "轻松回应，顺着话题聊。"),
    "HAPPY": ("开心", "听到好消息，一起庆祝。"),
    "EXCITED": ("兴奋", "遇到惊喜，热情回应。"),
    "CARING": ("关心", "听见困扰，先倾听再给建议。"),
    "CURIOUS": ("好奇", "发现新问题，试着一起探索。"),
    "TIRED": ("疲惫", "活力偏低，简短平和地回答。"),
    "CONFUSED": ("疑惑", "遇到不清楚的地方，先问清细节。"),
    "CAUTIOUS": ("谨慎", "收到表达反馈，调整措辞。"),
}
BASE = {"mood_value": 60, "energy": 70, "curiosity": 60, "familiarity": 10}


def analyze(text: str) -> dict:
    question = bool(re.search(r"[?？]|为什么|怎么|什么|吗[呢啊呀]?$|能否|多少|哪[个里]|谁", text))
    intent = (
        "遗忘"
        if re.search("忘记|不要记住|别记住", text)
        else "回忆"
        if question and re.search("我叫|我.*喜欢|记得|记住|我.*学习|我.*目标|我的名字|我是谁", text)
        else "记录"
        if "记住" in text
        else "提问"
        if question
        else "分享"
    )
    hits = []
    # 标点或转折切断否定范围，长词优先，避免“烦死”和“烦”重复计分。
    for clause in re.split(r"[，,。；;！？!?\n]|但是|不过|可是|然而|但", text):
        end = 0
        for match in MATCH.finditer(clause):
            word = match.group()
            prefix = clause[max(end, match.start() - 8) : match.start()]
            prefix = re.split(r"因为|所以|而且|只是|还是|觉得|说|我|今天|现在", prefix)[-1]
            neg = NEG.findall(MOD.sub("", prefix))
            mods = MOD.findall(prefix)
            factor = DEG[mods[-1]] if mods else 1.0
            label = WORDS[word]
            if len(neg) % 2:
                label = "困扰" if label == "积极" else "中性"
            targeted = bool(
                re.search(
                    r"你这样|你这么|你的(语气|回答|回复|说法)|你说|对你|你总|你又|机器人|大肥鱼|你别",
                    clause,
                )
            )
            if label == "不满" and not targeted and re.search("作业|考试|程序|老师|同学", clause):
                label = "困扰"
            if (
                label == "困扰"
                and targeted
                and word in ("喜欢", "讨厌", "烦", "烦死", "满意", "生气", "高兴")
            ):
                label = "不满"
            if word == "喜欢" and not targeted and (len(neg) % 2 or question):
                label = "中性"
            if question and re.search("你.*(开心|喜欢|高兴|难过|累)", clause) and not targeted:
                label = "中性"
            if intent == "回忆":
                label = "中性"
            hits.append(
                dict(
                    word=word,
                    neg=neg,
                    mods=mods,
                    label=label,
                    factor=factor,
                    target="角色" if targeted or label == "不满" else "自身或外部",
                )
            )
            end = match.end()
    # 后半句的转折具有更高权重。指向角色的明确反馈优先。
    useful = [h for h in hits if h["label"] != "中性"]
    best = next(
        (h for h in reversed(useful) if h["label"] == "不满"), useful[-1] if useful else None
    )
    feeling = best["label"] if best else "中性"
    if (
        feeling == "中性"
        and not question
        and re.search("终于.{0,12}(能|解决|成功|完成|修好)", text)
    ):
        feeling = "积极"
    power = min(2, (best["factor"] if best else 1) + 0.15 * min(3, len(re.findall("[!！]", text))))
    return dict(hits=hits, feeling=feeling, question=question, intent=intent, power=round(power, 2))


def describe(state, mood):
    name, reason = LABELS[mood]
    return dict(state, current_mood=mood, name=name, reason=reason)


def recover(old: dict, now: float) -> dict:
    if not old:
        return describe(dict(BASE, interaction_count=0, last_update_time=now), "NEUTRAL")
    hours = max(0, now - old["last_update_time"]) / 3600
    state = old.copy()
    for k in ("mood_value", "energy", "curiosity"):
        state[k] = round(BASE[k] + (old[k] - BASE[k]) * exp(-0.25 * hours), 3)
    if hours >= 3:
        state = describe(state, "NEUTRAL")
    return state


def choose(before, after, a):
    tag = a["feeling"]
    prev = before["current_mood"]
    if tag == "不满":
        return "CAUTIOUS"
    if tag == "困扰":
        return "CARING"
    if tag == "疑惑":
        return "CONFUSED"
    if a["question"]:
        return "CURIOUS"
    if after["energy"] < 22 or (prev == "TIRED" and after["energy"] < 32):
        return "TIRED"
    m = after["mood_value"]
    if (tag == "积极" and a["power"] >= 1.55) or m >= 86 or (prev == "EXCITED" and m >= 78):
        return "EXCITED"
    if tag == "积极" or m >= 73 or (prev == "HAPPY" and m >= 66):
        return "HAPPY"
    return "NEUTRAL"


def step(old: dict, text: str, now: float) -> dict:
    before = recover(old, now)
    a = analyze(text)
    mood = {"积极": 8, "困扰": -3, "疑惑": 0, "不满": -5, "中性": 0}[a["feeling"]]
    impact = dict(
        mood_value=round(mood * a["power"], 2),
        energy=2 if mood > 0 else -1,
        curiosity=6 if a["question"] or a["feeling"] == "疑惑" else -1,
        familiarity=round(0.7 * (1 - before["familiarity"] / 100), 3),
    )
    after = before.copy()
    for k, v in impact.items():
        after[k] = round(max(0, min(100, before[k] + v)), 3)
    after.update(last_update_time=now, interaction_count=before["interaction_count"] + 1)
    return dict(
        before=before, analysis=a, impact=impact, after=describe(after, choose(before, after, a))
    )


def current(s, now):
    result = s.rows("SELECT data FROM emotion_state")
    state = recover(json.loads(result[0]["data"]) if result else {}, now)
    return apply_feedback(s, state, now)


def apply_feedback(s, state, now):
    out = state.copy()
    effects = (
        s.rows("SELECT * FROM mood_feedback WHERE at>=? AND at<=?", now - 86400, now)
        if s.cfg["memory"]
        else []
    )
    out["reflection"] = sum(residual(e["delta"], now - e["at"]) for e in effects)
    out["attention"] = sum(residual(e["attention"], now - e["at"]) for e in effects)
    out["mood_value"] = max(0, min(100, out["mood_value"] + out["reflection"]))
    return out


def observe(s, source, text, now):
    found = s.rows("SELECT detail FROM emotion_history WHERE source=?", source)
    if found:
        return json.loads(found[0]["detail"])
    result = s.rows("SELECT data FROM emotion_state")
    event = step(json.loads(result[0]["data"]) if result else {}, text, now)
    stats = s.rows("SELECT * FROM daily_mood WHERE day=?", day(now))
    prior = apply_feedback(s, event["before"], now)
    if stats:
        r = stats[0]
        event["background"] = background(
            r["mood"] / r["count"] + prior["reflection"], r["energy"] / r["count"]
        )
    else:
        event["background"] = background(prior["mood_value"], prior["energy"])
    s.run(
        """INSERT INTO daily_mood VALUES(?,1,?,?) ON CONFLICT(day) DO UPDATE SET
        count=count+1,mood=mood+excluded.mood,energy=energy+excluded.energy""",
        day(now),
        event["after"]["mood_value"],
        event["after"]["energy"],
    )
    s.run(
        "INSERT INTO emotion_history(source,created,detail) VALUES(?,?,?)", source, now, dump(event)
    )
    s.run("INSERT OR REPLACE INTO emotion_state VALUES(1,?)", dump(event["after"]))
    return event
