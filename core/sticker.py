from random import Random

from PIL import Image

from app.paths import ROOT, config

CHOICES = {
    "HAPPY": "开心 得意",
    "EXCITED": "开心 惊讶 得意",
    "CARING": "安慰 平静",
    "CONFUSED": "疑惑 无语",
    "CURIOUS": "期待 疑惑",
    "NEUTRAL": "平静 期待",
    "TIRED": "疲惫 平静",
    "CAUTIOUS": "平静",
}


def choose(mood: str, text: str, recent: list, frequency: int, rng=None):
    rng = rng or Random()
    if rng.random() * 100 >= frequency:
        return None
    options = []
    weights = []
    for r in config("stickers"):
        name = r["filename"]
        matches = sum(k in text for k in r["keywords"])
        allowed = r["emotion"] in CHOICES[mood].split()
        if (
            (not allowed and (not matches or mood in ("CAUTIOUS", "CARING")))
            or not r["enabled"]
            or name in recent[:3]
        ):
            continue
        try:
            with Image.open(ROOT / "assets/stickers" / name) as image:
                image.verify()
        except (OSError, ValueError, SyntaxError):
            continue
        options.append(name)
        weights.append(r["weight"] * (1 + matches * 3))
    return rng.choices(options, weights)[0] if options else None
