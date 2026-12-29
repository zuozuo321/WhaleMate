"""手机仅经 Tailscale 访问指定会话。HTTP 线程只传递请求，Qt 线程持有数据库。"""

import hashlib
from pathlib import Path
import shutil
from services.phone_media import PhoneMedia
from services.request_song import parse_title
from core.sound import command
from core.memory import sensitive
import ipaddress
import json
import queue
import secrets
import time
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PySide6.QtCore import QObject, QTimer
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtWidgets import QDialog
from ui.common import button, label, layout
from services.worker import Worker

NETWORK = ipaddress.ip_network("100.64.0.0/10")
PORT = 38621


def address():
    for interface in QNetworkInterface.allInterfaces():
        if "tailscale" in (interface.name() + interface.humanReadableName()).lower():
            for entry in interface.addressEntries():
                ip = entry.ip().toString()
                if ip and ":" not in ip and ipaddress.ip_address(ip) in NETWORK:
                    return ip
    return ""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return

    def do_POST(self):
        if self.path != "/chat" or self.headers.get("Origin"):
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 24000:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError
            response = queue.Queue(1)
            self.server.requests.put_nowait((time.monotonic(), data, response))
            answer = response.get(timeout=6)
            if isinstance(answer, Path):
                with answer.open("rb") as stream:
                    self.send_response(200)
                    self.send_header(
                        "Content-Type", "audio/mpeg" if answer.suffix == ".mp3" else "audio/wav"
                    )
                    self.send_header("Content-Length", str(answer.stat().st_size))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.connection.settimeout(30)
                    shutil.copyfileobj(stream, self.wfile)
                return
            payload = json.dumps(answer, ensure_ascii=False).encode()
        except (ValueError, RecursionError, queue.Full, queue.Empty):
            return self.send_error(400)
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class Server(ThreadingHTTPServer):
    def verify_request(self, request, client_address):
        request.settimeout(5)
        ip = ipaddress.ip_address(client_address[0])
        return ip in NETWORK or ip.is_loopback


class Mobile(QObject):
    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.s = w.store
        self.media = PhoneMedia(w)
        self.server = None
        self.job = None
        self.code = ""
        self.partial = ""
        self.worker = Worker()
        self.worker.finished.connect(self.finish)
        self.worker.progress.connect(self.progress)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.process)
        self.dialog = None
        self.path = self.s.path.parent / "phone.json"
        try:
            self.link = json.loads(self.path.read_text("utf8"))
            if not isinstance(self.link, dict):
                self.link = {}
        except (OSError, ValueError):
            self.link = {}
        if not self.link.get("shared"):
            self.link.pop("hash", None)
            self.link["enabled"] = False
        if self.link.get("enabled") and not w.demo:
            self.start()

    def persist(self):
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self.link), "utf8")
        temp.replace(self.path)

    def start(self, host=None):
        if self.server or self.w.demo:
            return
        ip = host or address()
        if not ip:
            self.note("请在电脑安装并登录 Tailscale，然后点击开启。")
            return
        try:
            self.server = Server((ip, PORT), Handler)
        except OSError:
            self.note("启动失败，请检查是否已打开另一个桌面端。")
            return
        self.server.requests = queue.Queue(32)
        threading.Thread(target=self.server.serve_forever, args=(0.1,), daemon=True).start()
        self.timer.start(60)
        self.link["enabled"] = True
        self.persist()
        if not self.link.get("hash"):
            self.pair()
        self.show_state()

    def pair(self):
        if not self.server:
            return self.start()
        self.code = str(secrets.randbelow(90000000) + 10000000)
        self.expires = time.monotonic() + 300
        self.failures = 0
        self.show_state()

    def note(self, text):
        if self.dialog:
            self.status.setText(text)

    def show_state(self):
        if self.server:
            status = "已配对" if self.link.get("hash") else "等待配对"
            if self.code:
                status += "    配对码  " + self.code + "（5 分钟）"
            self.note("电脑地址  " + self.server.server_address[0] + "\n" + status)
        else:
            self.note("连接已关闭")

    def panel(self):
        if self.w.demo:
            return
        dlg = self.dialog = QDialog(self.w)
        dlg.setWindowTitle("手机协同")
        dlg.resize(460, 300)
        v = layout(dlg, pad=22)
        v.addWidget(label("连接安卓手机", "title"))
        v.addWidget(
            label(
                "两端登录同一个 Tailscale 网络，在手机输入电脑地址和配对码。配对成功后手机可查看并续聊日常空间的全部会话，并使用本机角色与记忆。",
                "muted",
                True,
            )
        )
        self.status = label("", "tag", True)
        v.addWidget(self.status)
        self.show_state()
        v.addWidget(button("开启并显示新配对码", self.pair, "primary"))
        v.addWidget(button("打开手机当前会话", self.open_chat, "soft"))
        v.addWidget(button("断开手机并撤销配对", self.revoke))
        dlg.exec()
        self.dialog = None

    def conversation(self):
        cid = self.link.get("cid")
        if not self.s.rows("SELECT id FROM conversations WHERE id=?", cid):
            cid = self.s.create("手机同步")
            self.link["cid"] = cid
            self.persist()
            self.w.refresh()
        return cid

    def open_chat(self):
        if not self.w.job:
            self.dialog.accept()
            self.w.select(self.conversation())
        else:
            self.note("请等当前回复完成后再打开")

    def process(self):
        self.media.check()
        if self.code and time.monotonic() > self.expires:
            self.code = ""
            self.show_state()
        for _ in range(6):
            if not self.server or self.server.requests.empty():
                break
            stamp, data, response = self.server.requests.get_nowait()
            if time.monotonic() - stamp > 5:
                continue
            try:
                result = self.handle(data)
            except Exception:
                result = {"error": "电脑端处理失败，请检查桌面端"}
            response.put(result)

    def handle(self, data):
        if "code" in data:
            if not self.code or str(data["code"]) != self.code or time.monotonic() > self.expires:
                if self.code:
                    self.failures += 1
                    if self.failures >= 5:
                        self.code = ""
                        self.show_state()
                return {"error": "配对码无效，请在电脑重新生成"}
            self.code = ""
            token = secrets.token_hex(32)
            self.link["shared"] = True
            self.link["hash"] = hashlib.sha256(token.encode()).hexdigest()
            self.persist()
            self.show_state()
            return {"token": token}
        digest = hashlib.sha256(str(data.get("token", "")).encode()).hexdigest()
        if not secrets.compare_digest(digest, self.link.get("hash", "")):
            return {"error": "请重新配对"}
        if "cid" in data:
            cid = int(data["cid"])
            if not self.s.rows("SELECT id FROM conversations WHERE id=?", cid):
                return {"error": "会话已删除，请刷新"}
            if cid != self.link.get("cid"):
                self.link["cid"] = cid
                self.persist()
        else:
            cid = self.conversation()
        if "download" in data or "listen" in data:
            mid = int(data.get("download", data.get("listen")))
            records = self.s.rows(
                "SELECT role,kind,reusable FROM messages WHERE cid=? AND id=?", cid, mid
            )
            if not records or records[0]["role"] != "assistant":
                return {"error": "消息不可用"}
            path = self.media.file(mid)
            if "download" in data:
                return path or {"error": "音频已过期"}
            if (
                not path
                and not self.media.task
                and records[0]["kind"] in ("模型", "离线规则")
                and records[0]["reusable"]
            ):
                self.media.start(cid, mid)
        text = data.get("text")
        if text:
            ident = str(data.get("id", ""))
            if not isinstance(text, str) or not 1 <= len(ident) <= 64:
                return {"error": "消息格式错误"}
            if ident not in self.link.get("recent", []):
                if self.job or self.w.job or self.w.audio.loop or self.w.audio.mic:
                    return {"error": "电脑正忙，请稍后发送"}
                self.w.roam.cancel()
                title = parse_title(text) if command(text)[0] in ("make", "full") else ""
                if title and not sensitive(text):
                    if self.media.task:
                        return {"error": "音频正在制作，请稍后点歌"}
                    with self.s.db:
                        mid = self.s.add(cid, "user", text, "点歌", self.s.now())
                        self.s.run("UPDATE messages SET reusable=0 WHERE id=?", mid)
                    self.media.start(cid, mid, title)
                    self.link["recent"] = (self.link.get("recent", []) + [ident])[-64:]
                    self.persist()
                    self.w.refresh()
                    return self.handle({"token": data["token"], "cid": cid})
                try:
                    self.job = self.w.controller.prepare(cid, text)
                except ValueError as exc:
                    return {"error": str(exc)}
                self.link["recent"] = (self.link.get("recent", []) + [ident])[-64:]
                self.stop = self.worker.start(self.job["source"], self.job, self.w.mode)
                self.persist()
                self.w.refresh()
        limit = max(1, min(500, int(data.get("limit", 80))))
        rows = self.s.history(cid, limit + 1)
        messages = []
        for row in rows[-limit:]:
            mid = row["id"]
            audio = self.media.file(mid)
            messages.append(
                dict(
                    id=mid,
                    role=row["role"],
                    content=row["content"],
                    kind=row["kind"],
                    audio=bool(audio),
                    speak=bool(row["reusable"] and row["kind"] in ("模型", "离线规则")),
                )
            )
        if self.job and self.job["cid"] == cid:
            messages.append(
                dict(role="assistant", content=self.partial or "正在思考…", kind="生成中")
            )
        return {
            "messages": messages,
            "cid": cid,
            "more": len(rows) > limit,
            "chats": [dict(id=r["id"], title=r["title"]) for r in self.s.chats()],
            "media": ("正在制作歌曲…" if self.media.task[3] else "正在合成语音…")
            if self.media.task
            else self.media.error,
            "busy": bool(self.job or self.w.job),
            "name": self.s.cfg["name"],
        }

    def progress(self, n, text):
        if self.job and n == self.job["source"]:
            self.partial = text

    def finish(self, n, text, error):
        if self.job and n == self.job["source"]:
            job, self.job = self.job, None
            self.partial = ""
            kind = "系统错误" if error else ("模型" if job["cfg"]["online"] else "离线规则")
            mid = self.w.controller.finish(job, error or text, kind)
            if mid and not error:
                with self.s.db:
                    self.s.run(
                        "INSERT OR REPLACE INTO voice_style VALUES(?,?)",
                        mid,
                        job["state"]["current_mood"],
                    )
            self.w.refresh()

    def shutdown(self):
        self.media.cancel()
        self.timer.stop()
        self.code = ""
        if self.job:
            self.stop.set()
            self.finish(self.job["source"], "", "手机连接已停止")
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def revoke(self):
        self.shutdown()
        self.link.pop("hash", None)
        self.link["enabled"] = False
        self.persist()
        self.show_state()
