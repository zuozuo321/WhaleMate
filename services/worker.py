import logging
from threading import Event, Thread
from time import monotonic

from PySide6.QtCore import QObject, Signal

from services import clients, credentials


class Worker(QObject):
    progress = Signal(int, str)
    finished = Signal(int, str, str)

    def start(self, number: int, job: dict, mode: str, key="") -> Event:
        stop = Event()
        Thread(target=self.run, args=(number, job, mode, key, stop), daemon=True).start()
        return stop

    def run(self, n, job, mode, key, stop):
        cfg = job["cfg"]
        reply = error = ""
        try:
            if cfg["online"] and mode != "demo":
                key = key or credentials.read(mode, cfg["url"])
                chunks = clients.online(cfg, job["messages"], key, stop)
            else:
                chunks = clients.offline(job, stop)
            last_emit = 0.0
            for part in chunks:
                if stop.is_set():
                    return
                reply += part
                if len(reply) > 50000:
                    raise clients.ServiceError("输出超过显示上限，请减少最大输出长度。")
                # 限制界面重排频率，最后的完成信号始终携带完整文本。
                if monotonic() - last_emit >= 0.035:
                    self.progress.emit(n, reply)
                    last_emit = monotonic()
            if not reply.strip():
                error = "没有收到文本，请检查模型和接口格式。"
        except clients.ServiceError as exc:
            error = str(exc)
        except Exception as exc:
            logging.warning("请求异常 %s", type(exc).__name__)
            error = "请求失败，请检查凭据、网络或模型设置。"
        if not stop.is_set():
            self.finished.emit(n, reply.strip(), error)
