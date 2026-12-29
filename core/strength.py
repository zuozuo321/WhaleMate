"""分数只在发生有效事件时结算。显示、查询使用相同的纯函数。"""

from datetime import datetime
from math import exp

DAY = 86400


def day(now: float) -> str:
    return datetime.fromtimestamp(now).date().isoformat()


def clamp(v: float, limit=100.0) -> float:
    return min(limit, max(0.0, v))


def initial(e: float, m: float, r: float, i: float) -> float:
    return clamp(8 + sum(w * clamp(x, 1) for w, x in zip((25, 12, 15, 30), (e, m, r, i))))


def decay(score: float, days: float, turns: int, days_half=45, turns_half=450) -> float:
    return score * 2 ** (-max(0, days) / days_half - max(0, turns) / turns_half)


def layer(score: float, previous="", lock="", trusted=True) -> str:
    if trusted and (
        lock in ("置顶", "自动") or (score >= 85 and lock != "撤销" and previous != "归档")
    ):
        return "永久"
    return "归档" if score < (32 if previous == "归档" else 25) else "活跃"


def losses(p: dict, now: float, u: int, cfg: dict) -> dict:
    time_only = decay(p["strength"], (now - p["anchor"]) / DAY, 0, cfg["half_days"])
    score = decay(time_only, 0, u - p["u"], turns_half=cfg["half_turns"])
    return dict(time=time_only - p["strength"], turn=score - time_only, current=score)


def factors(event: dict, relation: float, importance: int) -> dict:
    a = event.get("analysis", {})
    intensity = 0.0
    if a.get("feeling") not in ("中性", None):
        change = abs(event["after"]["mood_value"] - event["before"]["mood_value"])
        target = any(h["target"] == "角色" for h in a["hits"])
        intensity = clamp(
            0.44 * a["power"]
            + 0.035 * change
            + (0.15 if a["feeling"] in ("困扰", "不满") else 0)
            + (0.05 if target else 0),
            1,
        )
    return dict(
        E=intensity,
        M=event.get("background", {}).get("value", 0),
        R=clamp(relation, 1),
        I=importance / 5,
    )


def background(mood, energy):
    return dict(
        mood=mood,
        energy=energy,
        value=0.7 * clamp(abs(mood - 60) / 40, 1) + 0.3 * clamp(abs(energy - 70) / 70, 1),
    )


def residual(delta, age_seconds):
    return delta * exp(-max(0, age_seconds) / 14400)
