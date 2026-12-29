"""每个空间及 API 地址对应一个 Windows 通用凭据，不保存到数据库。"""

from urllib.parse import urlsplit

from win32ctypes.pywin32 import pywintypes, win32cred


def valid(url: str) -> bool:
    try:
        p = urlsplit(url)
        return bool(
            p.hostname
            and not p.username
            and not p.password
            and not p.query
            and not p.fragment
            and (
                p.scheme == "https"
                or (p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost", "::1"))
            )
        )
    except ValueError:
        return False


def target(mode, url):
    return "WhaleMateV21/" + mode + "/" + url.rstrip("/")


def read(mode, url):
    try:
        return win32cred.CredRead(target(mode, url), 1)["CredentialBlob"].decode("utf-16-le")
    except pywintypes.error as e:
        if e.winerror == 1168:
            return ""
        raise


def write(mode, url, key):
    name = target(mode, url)
    if key:
        win32cred.CredWrite(
            dict(Type=1, TargetName=name, Persist=2, UserName="WhaleMate", CredentialBlob=key), 0
        )
    elif read(mode, url):
        win32cred.CredDelete(name, 1)
