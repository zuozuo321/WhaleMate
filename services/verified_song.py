"""按精确曲目 ID 使用用户确认的版本。公开可访问与允许改编分开判断。"""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from services import catalog


def track_id(row):
    m = re.fullmatch(r"https://music\.163\.com/#/song\?id=(\d{1,15})", row["page"])
    return m[1] if m and row["source"] == catalog.SOURCES[0] else ""


def media_url(client, row):
    sid = track_id(row)
    if not sid:
        raise ValueError("请重新选择网易云曲目")
    response = client.head(
        "https://music.163.com/song/media/outer/url", params={"id": sid + ".mp3"}
    )
    url = urlsplit(response.headers.get("location", ""))
    if (
        not response.is_redirect
        or not re.fullmatch(r"m\d+\.music\.126\.net", url.hostname or "")
        or url.scheme not in ("https", "http")
        or url.username
        or url.password
        or url.port
        or not url.path.lower().endswith(".mp3")
    ):
        raise ValueError("该版本没有公开音轨，请换一个版本")
    return url._replace(scheme="https").geturl()


def checked(response):
    response.raise_for_status()
    size = int(response.headers.get("content-length", 0))
    if (
        response.status_code != 200
        or response.headers.get("content-type", "").split(";")[0].lower()
        not in ("audio/mpeg", "audio/mp3")
        or not 0 < size <= catalog.LIMIT
    ):
        raise ValueError("未返回完整的 MP3 音轨，或音频超过 48 MB")
    return size


def acquire(engine, row, title, approved_id, *, public=False):
    if not approved_id or track_id(row) != approved_id:
        raise ValueError("音源版本与授权不符")
    engine.check()
    engine.status(f"正在获取《{title}》 · {row['artist']}")
    file = engine.work / "track.mp3"
    with httpx.Client(timeout=18, headers=catalog.HEADERS, follow_redirects=False) as client:
        url = media_url(client, row)
        with client.stream("GET", url) as response:
            size = checked(response)
            with file.open("wb") as out:
                for block in response.iter_bytes(65536):
                    engine.check()
                    if out.tell() + len(block) > size:
                        raise ValueError("音轨长度异常")
                    out.write(block)
    if file.stat().st_size != size:
        raise ValueError("音轨不完整，请重试")
    engine.check()
    engine.ff(
        "-xerror",
        "-protocol_whitelist",
        "file,pipe",
        "-i",
        file,
        "-map",
        "0:a:0",
        "-f",
        "null",
        "-",
    )
    track = catalog.inspect_track(engine, file, row, row["title"], True)
    track.update(
        title=title,
        alias=row["title"],
        license="公开音轨 · 许可未核实" if public else "用户确认该版本可下载和本地转换",
        provider_id=approved_id,
    )
    return track


def preferred(base, title):
    from services.request_song import match

    file = Path(base) / "song_permissions.json"
    if not file.is_file():
        return None
    try:
        records = json.loads(file.read_text(encoding="utf-8-sig"))
        for r in records:
            if r["allowed"] is not True or not re.fullmatch(r"\d{1,15}", r["id"]):
                continue
            if match(title, r["title"], r["artist"]):
                return catalog.item(
                    catalog.SOURCES[0],
                    r["title"],
                    r["artist"],
                    "https://music.163.com/#/song?id=" + r["id"],
                )
    except (TypeError, KeyError, ValueError, OSError):
        return None
    return None


def versions(title, rows):
    from services.request_song import match

    seen = set()
    result = []
    for r in rows:
        sid = track_id(r)
        if not sid or sid in seen:
            continue
        if not match(title, r["title"], r["artist"]):
            continue
        seen.add(sid)
        result.append(r)
    return sorted(result, key=lambda x: not x["dry"])


def authorized(engine, title, row, sid):
    try:
        return acquire(engine, row, title, sid), "", []
    except InterruptedError:
        raise
    except (httpx.HTTPError, OSError, ValueError, KeyError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "网络或音轨读取失败"
        return None, reason + "，可重试或选择其他版本。", [row]


def remember_version(base: Path, row: dict) -> None:
    """只在用户确认且成功获取后写入。保留其他版本，损坏文件不覆盖。"""
    sid = track_id(row)
    if not sid:
        raise ValueError("无效曲目")
    file = Path(base) / "song_permissions.json"
    records = json.loads(file.read_text("utf-8-sig")) if file.exists() else []
    if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
        raise ValueError("授权记录格式异常")
    updated = [dict(id=sid, title=row["title"], artist=row["artist"], allowed=True)]
    updated.extend(r for r in records if r.get("id") != sid)
    temp = file.with_suffix(".json.tmp")
    temp.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(file)

def public_track(engine, title, rows, skip=""):
    """精确匹配优先清唱。只尝试公开接口，不写入用户的授权记录。"""
    tried = {skip}
    for wide in (False, True):
        engine.check()
        if wide:
            try:
                rows.extend(catalog.fetch(catalog.SOURCES[0], title, wide=True))
            except (httpx.HTTPError, OSError, KeyError, TypeError, ValueError):
                break
        for row in versions(title, rows):
            sid = track_id(row)
            if sid in tried:
                continue
            engine.check()
            tried.add(sid)
            try:
                return acquire(engine, row, title, sid, public=True)
            except InterruptedError:
                raise
            except (httpx.HTTPError, OSError, ValueError, KeyError):
                if len(tried) >= 5:
                    return None
    return None
