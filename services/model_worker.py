"""仅本机管道，工作线程串行使用同一模型。空闲后回收，切到翻唱前释放 GPU。"""
import atexit
import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path


class ModelWorker:
    def __init__(self):
        self.lock = threading.RLock()
        self.process = self.timer = self.folder = None
        self.key = None

    def alive(self, key):
        return self.key == key and self.process is not None and self.process.poll() is None

    def close(self, expected=None):
        with self.lock:
            if expected and expected is not self.timer:
                return
            if self.timer:
                self.timer.cancel()
                self.timer = None
            p, self.process = self.process, None
            if p:
                if p.poll() is None:
                    p.kill()
                p.wait()
                p.stdin.close()
            if self.folder:
                self.folder.cleanup()
                self.folder = None

    def request(self, key, cmd, job, check, status):
        with self.lock:
            check()
            if self.timer:
                self.timer.cancel()
                self.timer = None
            try:
                if not self.alive(key):
                    self.close()
                    status("首次加载本地模型…")
                    env = {k: v for k, v in os.environ.items() if not any(
                        x in k.upper() for x in ("KEY","SECRET","TOKEN","PASSWORD","PYTHONHOME","PYTHONPATH","_PYI_")
                    )}
                    env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
                    self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
                    self.process = subprocess.Popen(
                        [*cmd, "--worker"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, cwd=self.folder.name, env=env,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    self.key = key
                marker = job.with_suffix(".done")
                marker.unlink(missing_ok=True)
                p = self.process
                p.stdin.write((str(job.resolve()) + "\n").encode("utf8"))
                p.stdin.flush()
                deadline = time.monotonic() + 600
                while not marker.exists():
                    check()
                    if p.poll() is not None or time.monotonic() >= deadline:
                        raise ValueError("模型进程中断或超时，请重试")
                    time.sleep(.04)
                marker.unlink(missing_ok=True)
                self.timer = threading.Timer(300, lambda: self.close(threading.current_thread()))
                self.timer.daemon = True
                self.timer.start()
            except Exception:
                self.close()
                raise


WORKERS = {name: ModelWorker() for name in ("tts", "asr")}
for worker in WORKERS.values():
    atexit.register(worker.close)
