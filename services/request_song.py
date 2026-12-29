"""聊天点歌只发送解析出的曲名。开放许可音轨与仅可浏览的结果分开。"""

import re
import unicodedata
from pathlib import Path

import httpx

from core.memory import sensitive
from services import catalog


def parse_title(text: str) -> str:
    if len(text) > 180:
        return ""
    quoted = re.search(r"《([^《》]+)》", text)
    if quoted:
        title = quoted[1]
    else:
        text = re.sub(r"^(?:大?肥鱼[，, ]*)?(?:给我)?(?:点歌[：: ]*|来一首|点一首)", "唱", text)
        m = re.fullmatch(
            r"(?:大?肥鱼[，, ]*)?(?:你能不能|你能|能不能|可以|请你|麻烦你|我想听你|我想听|请|帮我|给我|来|你|帮忙|为我|在网上|上网|找一下|搜一下|再|想听| ){0,6}(?:翻唱|清唱|演唱|唱|放)(?:一下|一首|首|一段|段|整首|完整版|个)?\s*(.+?)",
            text.strip(" 。，！!？?"),
        )
        if not m:
            return ""
        title = re.sub(
            r"(?:的副歌|副歌部分|的完整版|完整版|给我听|好不好|可以吗|吧|好吗|行吗|吗)$", "", m[1]
        ).strip()
        if re.search(
            r"^(?:首|整|完整版|一首吧|首吧|一首歌吧|歌|一首歌|一首|首歌|段|个|一段|完|整首|完整版|什么|一下|刚才|上次|这首|那首|之前|完刚才|给我|一首吧|首吧|点歌|一首清唱|首清唱)$|刚才|上一首|从.*开始|首歌|首.*的歌|[，,。！？!?：:；;]",
            title,
        ):
            return ""
    title = title.strip()
    if (
        not normal(title)
        or not 1 <= len(title) <= 60
        or not re.fullmatch(r"[\w \-'’·&+.!?（）()]+", title)
        or sensitive(title)
    ):
        return ""
    return title


def normal(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def match(title, name, artist=""):
    # 拒绝仅子串相似的曲目，避免把同名翻唱或其他作品误作请求。
    if normal(title) == normal(name):
        return True
    stripped = re.sub(
        r"(?i)[\s（(\[【_-]*(清唱版?|无伴奏版?|干声|纯人声|a\s*cap+el+la|vocals? only)[\]）)】\s]*$",
        "",
        name,
    )
    parts = re.split(r"\s+[-–—]\s+", stripped)
    options = [stripped]
    if artist and len(parts) == 2 and normal(parts[0]) == normal(artist):
        options.extend([parts[1], artist + "的" + parts[1]])
    if artist:
        options.append(artist + "的" + stripped)
    return any(normal(title) == normal(x) for x in options)


def local(rows, title):
    return [
        r
        for r in rows
        if r.get("authorized")
        and Path(r["src"]).is_file()
        and (
            match(title, r["title"], r.get("version", ""))
            or any(normal(title) == normal(a) for a in re.split("[,，]", r.get("alias", "")))
        )
    ]


def select_file(files, title, artist):
    good = []
    for filename in files:
        name = Path(filename).stem
        if re.search(r"remix|instrumental|karaoke|伴奏版|纯伴奏|backing track", name, re.I):
            continue
        name = re.sub(r"^(?:\d+[-_. ]+)+", "", name)
        if artist and name.casefold().startswith(artist.casefold()):
            name = name[len(artist) :].lstrip("-_ ")
        if (
            match(title, name, artist)
            or normal(name) == normal(title.split("的")[-1])
            and "的" in title
            and title.startswith(artist + "的")
        ):
            good.append(filename)
    good.sort(key=lambda f: not catalog.dry(f))
    if len(good) > 1 and catalog.dry(good[0]) == catalog.dry(good[1]):
        return None
    return good[0] if good else None


def resolve(engine, title):
    from services.verified_song import preferred, track_id, authorized

    trusted = preferred(engine.work.parent, title)
    if trusted:
        result = authorized(engine, title, trusted, track_id(trusted))
        if result[0]:
            return result
    engine.status(f"正在网上找《{title}》 · 优先清唱")
    query = title
    if "的" in title:
        artist, _, song = title.partition("的")
        if artist and song:
            query = song
    rows, status = catalog.discover(title, catalog.SOURCES, engine)
    # 清唱目录没有精确命中时再查混音目录，混音会先做分离。
    for attempt in range(2):
        choices = [
            r for r in rows if catalog.permitted(r) and match(title, r["title"], r["artist"])
        ]
        if choices:
            break
        if attempt == 0:
            engine.status("没找到匹配的开放清唱，正在查找可分离的原曲…")
            try:
                extra = catalog.fetch(catalog.SOURCES[3], query, wide=True)
                rows.extend(extra)
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                pass
    choices.sort(key=lambda x: not x["dry"])
    from services.verified_song import public_track
    # 先找开放清唱，再尝试平台公开音轨，最后尝试剩余开放混音。
    choices = [r for r in choices if r["dry"]][:4] + [None] + [
        r for r in choices if not r["dry"]
    ][:4]
    for r in choices:
        if r is None:
            track = public_track(engine, title, rows, track_id(trusted) if trusted else "")
            if track:
                return track, "", rows
            continue
        engine.check()
        try:
            filename = ""
            if r["identity"]:
                filename = select_file(catalog.archive_files(r), title, r["artist"])
                if not filename:
                    continue
            engine.status(f"找到《{title}》 · 正在获取并检查音轨")
            track = catalog.download(engine, r, filename)
            track["alias"] = title
            return track, "", rows
        except InterruptedError:
            raise
        except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError):
            continue
    if len(choices) > 1:
        reason = "找到了同名条目，但无法确认唯一音轨或下载失败。"
    elif rows:
        reason = "只找到候选页面，暂无曲名匹配且可用于转换的开放音频。"
    else:
        reason = "暂时没找到可用音源。"
    if any(not status.get(s, "").endswith(" 条") for s in catalog.SOURCES[2:]):
        reason += " 部分开放曲库暂不可用。"
    if trusted:
        reason = result[1]
        rows = [trusted] + rows
    return None, reason, rows
