"""本地控制语法。只有未被消费的文字才送入聊天。"""

import re
from difflib import SequenceMatcher

SPEED = {"HAPPY": 1.06, "EXCITED": 1.06, "CARING": 0.92, "CURIOUS": 1.02, "TIRED": 0.95}


def spoken(text: str) -> str:
    text = re.sub(r"(?s)<think>.*?(?:</think>|$)|Traceback \(most recent call last\).*", " ", text)
    text = re.sub(
        r"(?s)<!--.*?-->|"
        + chr(96)
        + r"{3}.*?(?:"
        + chr(96)
        + r"{3}|$)|\$\$.*?\$\$|\\\[.*?\\\]|<[^>]*>|https?://[^\s，。！？]+",
        " ",
        text,
    )
    text = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", text)
    return re.sub(r"[\s*#_~" + chr(96) + r"]+", " ", text).strip()


def sentences(text: str, final: bool) -> tuple[list, str]:
    # 只消费已经提交的前缀，保留短尾句。无标点长文也限制单次推理长度。
    chunks = []
    start = 0
    for i, char in enumerate(text, 1):
        size = i - start
        if (size >= 8 and char in "。！？!?；\n"
                or size >= 24 and char in "，,、：: "
                or size >= 64):
            chunks.append(text[start:i])
            start = i
    if final and text[start:]:
        chunks.append(text[start:])
        start = len(text)
    return chunks, text[start:]


def song_question(text: str) -> bool:
    """回顾已播放的歌，避免把“你唱了什么”解析成新歌名。"""
    return bool(re.search(
        r"(?:刚才|刚刚|之前|上次|刚|最近|上一首|你|肥鱼).{0,8}(?:唱|放)(?:的|过|了|完|的是|歌了|的是哪|什么|哪)|"
        r"^(?:唱了什么|唱的什么|唱的是|唱完了吗|唱的哪|上一首是什么)|你知道自己唱",
        text,
    ) and not re.search(r"把刚才那首唱完|唱完这首|唱完这段|唱完《|再唱|继续唱|别唱了|不要唱|停止播放|唱完整版|唱完整首", text))


def command(text: str) -> tuple[str, str]:
    t = text.strip(" 。，！!~")
    if song_question(t):
        return "", text
    if re.search(
        "不喜欢.*唱|你会唱.*吗|听[他她别人]+唱|昨天.*唱|曾经.*唱|我会唱|唱过|唱得|唱的[《歌]|不能唱|不想唱|别帮我唱|禁止唱|不需要唱",
        t,
    ):
        return "", text
    if len(t) > 180 or re.search(
        "别唱(?!了)|不许唱|不要给我唱|别给我唱|不想让你唱|不想你唱|别再唱|你唱过|唱歌技巧|这首歌怎么样|谁唱的|怎么评价|说的是",
        t,
    ):
        return "", text
    if re.search(
        "歌词里|引用|为什么|怎么会|怎么唱|什么意思|讨论|“|说过|不想听|不要唱|不唱|会唱歌吗", t
    ):
        return "", text
    if re.search("别用语音|关闭语音|只看文字", t):
        return "mute", ""
    if t in ("恢复语音", "打开语音", "语音回复", "用语音回复我", "开启语音回复"):
        return "voice", ""
    if re.search("别唱了|停止播放|停止唱歌", t):
        return "stop", re.split("别唱了|停止播放|停止唱歌", t)[-1].strip("，, ")
    if t in ("停一下", "暂停", "暂停播放"):
        return "pause", ""
    if "伴奏" in t and re.search("小|轻|低|大", t):
        return "gain", t
    if t in ("继续刚才那首", "继续播放", "继续唱", "从刚才那里继续", "继续"):
        return "resume", t
    if re.search(r"(?:唱|点歌|来一首).*《[^》]+》", t):
        return "make", t
    if re.search("唱完|唱整首|唱完整版", t):
        return "full", t
    if t in ("换首", "换一首", "下一首", "上一首"):
        return "prev" if t == "上一首" else "next", t
    if re.match(
        r"^(?:大?肥鱼[，, ]*)?(?:请你|你能不能|你能|能不能|可以|麻烦你|我想听你|我想听|请|帮我|给我|来|你|帮忙|为我|在网上|上网|找一下|搜一下|再| ){0,6}(?:翻唱|演唱|唱).+",
        t,
    ) and not re.search("唱歌的|唱得|唱的|唱歌吗|唱过|唱法|唱功|唱片|唱完了|唱错", t):
        return "make", t
    if re.match(r"^(?:大?肥鱼[，, ]*)?(?:给我)?(?:点歌|来一首|点一首).+", t):
        return "make", t
    if re.search(r"唱一?段|唱一?首|放一首|想听|听副歌|清唱|唱《|从.{1,6}分.*开始|^唱歌$", t):
        return "make", t
    return "", text


def candidates(rows: list, text: str) -> list:
    match = re.search("《(.+?)》", text)
    query = (
        match[1]
        if match
        else re.sub(
            r"^(?:.*?给我|肥鱼，)?(?:想听|唱一?段|唱一?首|清唱|只听|放一首)|的?副歌|从.*开始|的$",
            "",
            text,
        )
    )
    if "放一首" in text and not match:
        query = ""
    if query in ("", "歌", "吧", "刚才那首", "这首"):
        return rows

    def score(row):
        names = [row["title"], *re.split("[,， ]+", row["alias"])]
        return max(
            [
                1
                if query == n
                else 0.92
                if n in query or query in n
                else SequenceMatcher(None, query, n).ratio()
                for n in names
                if n
            ]
            + [0.85 if not match and query in row["tags"] else 0]
        )

    best = max(map(score, rows), default=0)
    return [r for r in rows if best >= 0.62 and score(r) == best]
