"""只搜索公开元数据。下载仅接受经用户核对的开放音源，禁止任意 URL。"""

import hashlib
import html
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

import httpx

SOURCES = ("网易云音乐", "B 站", "Openverse", "Internet Archive")
HEADERS = {"User-Agent": "WhaleMate/2.1.3 (desktop music discovery)"}
EXT = {".wav", ".mp3", ".flac", ".ogg", ".oga", ".m4a", ".opus"}
LIMIT = 48 * 1024 * 1024


def clean(value):
    if isinstance(value, list):
        value = " / ".join(map(str, value))
    return html.unescape(re.sub("<[^>]*>", "", str(value or ""))).strip()[:150]


def dry(title):
    if re.search(
        r"伴奏版|纯伴奏|非清唱|有伴奏|instrumental|karaoke|remix|backing track", title, re.I
    ):
        return False
    return bool(
        re.search(
            r"无伴奏|清唱|干声|纯人声|阿卡贝拉|人声分轨|a[\s_-]*cap+el+la|vocals? only|isolated vocals?",
            title,
            re.I,
        )
    )


def item(source, title, artist, page, lic="", media="", identity="", hint=False):
    return dict(
        source=source,
        title=clean(title),
        artist=clean(artist),
        page=page,
        license=clean(lic),
        media=media,
        identity=identity,
        dry=dry(clean(title)) or hint,
    )


def permitted(row):
    return row["source"] in SOURCES[2:] and bool(
        re.fullmatch(
            r"https?://creativecommons\.org/(?:publicdomain/zero/1\.0|licenses/by(?:-nc)?(?:-sa)?/(?:[1-4]\.0|2\.5))/?",
            row["license"],
        )
    )


def safe(url, archive=False):
    u = urlsplit(url)
    host = u.hostname or ""
    if u.scheme != "https" or u.username or u.password or u.port not in (None, 443):
        return False
    if archive:
        return host == "archive.org" or bool(
            re.fullmatch(r"(?:ia|dn|ia8)[\w-]*\.(?:[a-z]{2}\.)?archive\.org", host)
        )
    return host in {
        "upload.wikimedia.org",
        "cdn.freesound.org",
        "freesound.org",
        "files.freemusicarchive.org",
        "ccmixter.org",
        "www.ccmixter.org",
    }


def search_link(source, q):
    term = quote((q + " 清唱").strip())
    return [
        f"https://music.163.com/#/search/m/?s={term}&type=1",
        f"https://search.bilibili.com/all?keyword={term}",
        "https://openverse.org/search/audio/?q=" + quote(q + " acapella"),
        "https://archive.org/search?query=" + quote(q + " acapella"),
    ][SOURCES.index(source)]


def get(client, url, **params):
    r = client.get(url, params=params)
    r.raise_for_status()
    return r.json()


def fetch(source, q, wide=False):
    term = (q + " 清唱").strip()
    with httpx.Client(timeout=8, headers=HEADERS) as c:
        if source == SOURCES[0]:
            data = get(
                c, "https://music.163.com/api/search/get", s=q if wide else term, type=1, limit=20, offset=0
            )
            if data.get("code") != 200:
                raise ValueError("平台暂不可用")
            return [
                item(
                    source,
                    x["name"],
                    [a["name"] for a in x["artists"]],
                    "https://music.163.com/#/song?id=" + str(int(x["id"])),
                )
                for x in data["result"].get("songs", [])
            ]
        if source == SOURCES[1]:
            data = get(
                c,
                "https://api.bilibili.com/x/web-interface/search/type",
                search_type="video",
                keyword=term,
            )
            if data.get("code") != 0:
                raise ValueError("请使用站内搜索")
            return [
                item(source, x["title"], x["author"], "https://www.bilibili.com/video/" + x["bvid"])
                for x in data["data"].get("result", [])
                if re.fullmatch("BV[0-9A-Za-z]+", x["bvid"])
            ]
        if source == SOURCES[2]:
            data = get(
                c,
                "https://api.openverse.org/v1/audio/",
                q=(q + " acapella").strip(),
                license="cc0,by,by-sa,by-nc,by-nc-sa",
                page_size=16,
            )
            return [
                item(
                    source,
                    x["title"],
                    x.get("creator"),
                    "https://openverse.org/audio/" + quote(x["id"], safe="") + "/",
                    x.get("license_url") or "",
                    x.get("url") or "",
                )
                for x in data["results"]
            ]
        words = " ".join(re.findall(r"\w+", q))
        query = 'mediatype:audio AND (subject:acapella OR subject:acappella OR title:"a cappella" OR title:清唱) AND licenseurl:*creativecommons.org*'
        if wide:
            query = "mediatype:audio AND licenseurl:*creativecommons.org*"
        if words:
            query += ' AND "' + words + '"'
        data = get(
            c,
            "https://archive.org/advancedsearch.php",
            q=query,
            **{
                "fl[]": ["identifier", "title", "creator", "licenseurl"],
                "rows": 60,
                "output": "json",
            },
        )
        return [
            item(
                source,
                x.get("title", ""),
                x.get("creator"),
                "https://archive.org/details/" + x["identifier"],
                x.get("licenseurl", ""),
                identity=x["identifier"],
            )
            for x in data["response"]["docs"]
            if re.fullmatch(r"[\w.-]+", x["identifier"]) and x["identifier"] not in (".", "..")
        ]


def discover(q, sources, engine):
    rows = []
    status = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = {pool.submit(fetch, s, q): s for s in sources}
        for future in as_completed(pending):
            engine.check()
            s = pending[future]
            try:
                found = future.result()
                rows.extend(found)
                status[s] = str(len(found)) + " 条"
            except httpx.HTTPStatusError as exc:
                status[s] = f"HTTP {exc.response.status_code} · 可站内搜"
            except (ValueError, KeyError, TypeError, httpx.HTTPError):
                status[s] = "暂不可用 · 可站内搜"
    rows = list({x["page"]: x for x in rows if x["title"]}.values())
    rows.sort(
        key=lambda r: (
            not r["dry"],
            not permitted(r),
            q.casefold() not in r["title"].casefold(),
            r["title"],
        )
    )
    return rows, status


def archive_files(row):
    ident = row["identity"]
    if not re.fullmatch(r"[\w.-]+", ident) or ident in (".", ".."):
        raise ValueError("无效条目")
    with httpx.Client(timeout=10, headers=HEADERS) as client:
        data = get(client, "https://archive.org/metadata/" + ident)
    if data["metadata"].get("licenseurl") != row["license"]:
        raise ValueError("许可信息已变化，请刷新核对")
    files = [
        x["name"]
        for x in data["files"]
        if x.get("source") == "original"
        and Path(x["name"]).suffix.lower() in EXT
        and not x.get("private")
        and 0 < int(x.get("size") or 0) <= LIMIT
        and ".." not in x["name"]
    ]
    return sorted(files, key=lambda f: not dry(f))


def download(engine, row, filename=""):
    if not permitted(row):
        raise ValueError("仅支持已核对的 CC0、CC BY、CC BY-SA 条目")
    archive = row["source"] == SOURCES[3]
    url = row["media"]
    if archive:
        url = (
            "https://archive.org/download/"
            + quote(row["identity"], safe="")
            + "/"
            + quote(filename)
        )
    suffix = Path(urlsplit(url).path).suffix.lower()
    if suffix not in EXT:
        raise ValueError("未提供受支持的直链，请在来源页获取授权文件")
    path = engine.work / ("audio" + suffix)
    with httpx.Client(timeout=12, headers=HEADERS) as c:
        for _ in range(5):
            engine.check()
            if not safe(url, archive):
                raise ValueError("来源地址不在支持范围，请从来源页获取文件")
            with c.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    continue
                r.raise_for_status()
                if int(r.headers.get("content-length", 0)) > LIMIT:
                    raise ValueError("文件超过 48 MB")
                with path.open("wb") as f:
                    for data in r.iter_bytes(65536):
                        engine.check()
                        if f.tell() + len(data) > LIMIT:
                            raise ValueError("文件超过 48 MB")
                        f.write(data)
                break
        else:
            raise ValueError("跳转过多")
    return inspect_track(engine, path, row, filename, True)


def inspect_track(engine, path, row, filename="", managed=False):
    engine.check()
    path = Path(path)
    with path.open("rb") as f:
        if f.read(128).lstrip().startswith((b"#EXT", b"<", b"[playlist]")):
            raise ValueError("不支持网页或播放列表")
        f.seek(0)
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    duration = engine.probe(path)
    if managed:
        folder = engine.work.parent / "library"
        folder.mkdir(exist_ok=True)
        dest = folder / (digest + path.suffix.lower())
        engine.check()
        if not dest.exists():
            path.replace(dest)
        path = dest
    return dict(
        src=str(path),
        bed="",
        type="干声" if row["dry"] else "混音",
        duration=duration,
        title=row["title"],
        version=row["artist"],
        alias="",
        tags=row["source"] + (" 清唱" if row["dry"] else ""),
        start=0,
        end=min(25, duration),
        cs=0,
        ce=0,
        shift=0,
        steps=20,
        level=100,
        authorized=True,
        origin=row["page"],
        license=row["license"],
        original=filename,
        sha256=digest,
    )


def scan(engine, folder, known):
    result = []
    errors = 0
    for p in Path(folder).iterdir():
        engine.check()
        if not p.is_file() or p.is_symlink() or p.suffix.lower() not in EXT or str(p) in known:
            continue
        try:
            result.append(inspect_track(engine, p, item("授权目录", p.stem, "", "")))
        except (ValueError, OSError, KeyError):
            errors += 1
        if len(result) >= 80:
            break
    return result, errors
