"""音频焦点、录音和任务代次。所有回调在 Qt 线程内检查后分发。"""

import ctypes
import json
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtMultimedia import (
    QAudioFormat,
    QAudioOutput,
    QAudioSource,
    QMediaDevices,
    QMediaPlayer,
)
from PySide6.QtWidgets import QApplication, QComboBox, QFileDialog, QSlider

from core.sound import SPEED, command, sentences
from services.audio import Engine, defaults, prune
from ui.common import box, button, confirm, label, layout


def choose(w):
    return QFileDialog.getOpenFileName(
        w, "选择有权使用的本地音频", "", "音频 (*.wav *.mp3 *.flac *.m4a *.ogg *.aac)"
    )[0]


class Audio(QObject):
    result = Signal(str, str, object)

    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.s = w.store
        rows = self.s.rows("SELECT body FROM audio_settings")
        self.cfg = defaults() | (json.loads(rows[0]["body"]) if rows else {})
        self.base = Path(self.s.path).parent / "media"
        self.base.mkdir(exist_ok=True)
        self.jobs = {}
        self.result.connect(self.dispatch)
        self.output = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.output)
        self.player.mediaStatusChanged.connect(self.changed)
        self.player.errorOccurred.connect(lambda *a: self.note("无法播放，请检查设备和文件"))
        self.player.positionChanged.connect(self.move)
        self.player.durationChanged.connect(lambda d: self.w.chat.seek.setMaximum(d))
        self.output.setVolume(self.cfg["volume"] / 100)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.mic = None
        self.song_event = None
        self.loop = False
        self.voice = False
        self.queue = []
        self.ready = []
        self.channel = ""
        self.reading = None
        self.draft = None
        self.stream = None
        self.devices = QMediaDevices(self)
        self.devices.audioInputsChanged.connect(self.device_changed)
        QApplication.instance().installEventFilter(self)
        self.files = set()
        self.audition_dir = None
        self.passed = set()
        self.guard = QTimer(self)
        self.guard.timeout.connect(self.guard_media)
        self.guard.start(250)
        for p in self.base.glob("job-*"):
            if time.time() - p.stat().st_mtime > 86400:
                shutil.rmtree(p, ignore_errors=True)
        prune(self.base / "tracks", self.cfg["limit"])

    def guard_media(self):
        if self.reading and (
            self.s.state["revision"] != self.reading[1] or not self.allowed(self.reading[0])
        ):
            self.silence()
        for path in list(self.files):
            if path == self.audition_dir:
                continue
            if path in (item[2] for item in self.jobs.values()):
                continue
            if any(f.parent == path for f in self.ready):
                continue
            if self.draft and self.draft.parent == path:
                continue
            if Path(self.player.source().toLocalFile()).parent == path:
                if self.channel:
                    continue
                self.player.setSource(QUrl())
            shutil.rmtree(path, ignore_errors=True)
            if not path.exists():
                self.files.discard(path)

    def save(self):
        with self.s.db:
            self.s.run("INSERT OR REPLACE INTO audio_settings VALUES(1,?)", json.dumps(self.cfg))

    def bar(self, chat, foot):
        row = layout(h=True, gap=6)
        foot.addLayout(row)
        chat.mic = button(" 按住说话", name="soft", key="mic", tip="松开转写，Esc 取消")
        chat.mic.pressed.connect(self.record)
        chat.mic.released.connect(self.end)
        row.addWidget(chat.mic)
        chat.mode = QComboBox()
        chat.mode.setObjectName("voiceMode")
        chat.mode.addItems(["只看文字", "按需朗读", "语音对话", "始终语音回复"])
        chat.mode.setToolTip("语音对话只回复语音输入。始终语音回复也会读出文字聊天的回答。")
        chat.mode.setCurrentIndex(self.cfg["mode"])
        chat.mode.currentIndexChanged.connect(self.set_mode)
        row.addWidget(chat.mode)
        chat.loop = button("连续对话", self.continuous, "small")
        row.addWidget(chat.loop)
        row.addStretch()
        row.addWidget(button(" 点歌", lambda: self.w.go(4), "small", "music"))
        toggle = button(" 音频", name="small", key="wave", tip="录音、进度与播放控制")
        toggle.setCheckable(True)
        row.addWidget(toggle)
        chat.audio_box, sub = box("card", pad=(10, 4, 10, 4), gap=2)
        chat.audio_box.hide()
        foot.addWidget(chat.audio_box)
        toggle.toggled.connect(chat.audio_box.setVisible)
        chat.audio_toggle = toggle
        chat.sound = label("本地音频  ·  未监听", "muted", True)
        sub.addWidget(chat.sound)
        row = layout(h=True, gap=2)
        sub.addLayout(row)
        chat.tap = button("录音", lambda: self.end() if self.mic else self.record(), "small")
        row.addWidget(chat.tap)
        chat.preview = button("试听草稿", lambda: (
            self.play(self.draft, "draft") if self.draft else self.note("请先录音或导入语音")
        ), "small")
        row.addWidget(chat.preview)
        row.addWidget(button("暂停 / 继续", self.toggle, "small"))
        chat.seek = QSlider(Qt.Horizontal)
        chat.seek.sliderMoved.connect(self.player.setPosition)
        row.addWidget(chat.seek, 1)
        row.addWidget(button("停止", self.stop, "small"))
        row.addWidget(button("取消", self.discard, "small"))
        row.addWidget(button("工坊", lambda: self.w.go(5), "small"))

    def note(self, t):
        chat = self.w.chat
        chat.sound.setText(t)
        if self.w.tabs.currentIndex() == 0 and t not in ("已停止", "语音回复已播完") and not t.startswith("已切换"):
            chat.audio_toggle.setChecked(True)
        if hasattr(self.w, "studio"):
            self.w.studio.status.setText(t)

    def preheat(self):
        if self.w.mode != "personal" or self.cfg["mode"] < 2 or "song" in self.jobs:
            return
        for kind in ("tts", "asr"):
            key = "warm_" + kind
            if key not in self.jobs:
                self.start(key, lambda e, k=kind: e.warmup(k), lambda _: None)

    def set_mode(self, i):
        self.cfg["mode"] = i
        self.save()
        if i < 2 and self.loop:
            self.discard()
        if i == 0:
            self.silence()
        if i >= 2:
            self.preheat()
        else:
            self.cancel("warm_tts")
            self.cancel("warm_asr")
        self.note("已切换 · " + self.w.chat.mode.currentText())

    def busy(self):
        return bool(self.jobs or self.mic or self.loop or self.channel or self.draft)

    def cancel(self, key):
        item = self.jobs.pop(key, None)
        if item:
            item[0].set()

    def start(self, key, fn, done):
        self.cancel(key)
        self.w.roam.cancel()
        work = self.base / ("job-" + uuid.uuid4().hex)
        work.mkdir()
        self.files.add(work)
        token = threading.Event()
        self.jobs[key] = (token, done, work)
        cfg = self.cfg.copy()

        def post(value):
            if key.startswith("warm_") and isinstance(value, str):
                return
            if not token.is_set():
                try:
                    self.result.emit(key, work.name, value)
                except RuntimeError:
                    token.set()

        def run():
            try:
                post((True, fn(Engine(cfg, work, token, post))))
            except Exception as exc:
                post(
                    (
                        False,
                        str(exc)
                        if isinstance(exc, ValueError)
                        else "处理失败，请核对模型、路径及音轨",
                    )
                )
            finally:
                if token.is_set():
                    shutil.rmtree(work, ignore_errors=True)

        threading.Thread(target=run, daemon=False).start()

    @Slot(str, str, object)
    def dispatch(self, key, uid, value):
        if key not in self.jobs or self.jobs[key][2].name != uid:
            return
        if isinstance(value, str) and value.endswith("推理通过"):
            self.passed.add(value)
            self.w.studio.history.setText("本次运行  ·  " + "   ".join(sorted(self.passed)))
        if isinstance(value, str):
            self.note(value)
            if key == "lab":
                self.w.studio.workshop.note.setText(value)
            if key == "song":
                self.w.music.progress.setText(value)
            return
        _, done, work = self.jobs.pop(key)
        ok, x = value
        if ok:
            done(x)
        else:
            if not key.startswith("warm_"):
                self.note(x)
            if key == "song":
                self.w.music.progress.setText(x)
            if key in ("speech", "asr"):
                self.exit_loop()
            if key == "lab":
                self.w.studio.workshop.note.setText(x)
            if key == "speech":
                self.silence()
            if key in ("import", "ref"):
                self.w.music.progress.setText(x)
            if key in ("catalog", "library", "files", "tracks"):
                self.w.music.catalog.note(x + " · 可在来源页核对或关联本地授权文件")
            if key == "inspect":
                self.w.studio.report.setText(x)
        if not ok or key not in ("speech", "asr", "lab"):
            shutil.rmtree(work, ignore_errors=True)

    def move(self, ms):
        if not self.w.chat.seek.isSliderDown():
            self.w.chat.seek.setValue(ms)
        if self.channel == "song" and self.player.isPlaying():
            if self.song_event and not self.song_event["mid"] and ms > self.song_event["start"]:
                self.log_song()
            self.w.music.position = ms
            self.w.music.remember()

    def log_song(self, finished=False):
        event = self.song_event
        if not event or event["cid"] != self.w.cid:
            return
        action = "我唱完了" if finished else "我开始唱了"
        content = action + "《" + event["title"] + "》" + event["part"] + "。"
        with self.s.db:
            if not event["mid"]:
                event["mid"] = self.s.add(self.w.cid, "assistant", content, "翻唱", self.s.now())
            elif finished:
                self.s.run("UPDATE messages SET content=? WHERE id=? AND cid=? AND kind='翻唱'",
                           content, event["mid"], self.w.cid)
        if not finished:
            self.w.mobile.media.register(event["mid"],self.player.source().toLocalFile())
        if not self.w.job:
            self.w.refresh()

    def play(self, path, channel="preview", position=0, speed=1):
        if self.mic or not path or not Path(path).is_file():
            self.note("请结束录音，或检查音频是否存在")
            return
        if channel != "speech":
            self.silence()
        self.w.roam.cancel()
        self.channel = ""
        self.player.stop()
        self.song_event = None
        if channel == "song" and self.w.music.current:
            song = self.w.music.current
            lo, hi = self.w.music.bounds
            part = "片段" if position or lo or hi < song["duration"] - 0.1 else "（整曲）"
            self.song_event = dict(cid=self.w.cid, title=song["title"][:120], part=part,
                                   start=position, mid=None)
        self.channel = channel
        self.offset = position
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.setPlaybackRate(self.cfg["rate"] / 100 * speed)
        self.player.setPosition(position)
        self.player.play()
        self.note(
            "正在播放 · " + dict(song="歌曲", speech="朗读", draft="转写草稿").get(channel, "试听")
        )

    def changed(self, state):
        if state == QMediaPlayer.LoadedMedia and getattr(self, "offset", 0):
            self.player.setPosition(self.offset)
            self.offset = 0
        if state == QMediaPlayer.EndOfMedia:
            kind = self.channel
            self.channel = ""
            if kind == "speech":
                # 等待 Qt 完成上一轨的状态切换，再装入下一段。
                QTimer.singleShot(0, self.pump)
            elif kind == "song":
                if self.song_event and self.song_event["mid"]:
                    self.log_song(True)
                self.w.music.position = 0
                self.w.music.remember()

    def toggle(self):
        if not self.channel or self.mic:
            return
        if self.player.isPlaying():
            self.player.pause()
            self.w.music.suspended = True
            self.note("已暂停")
        else:
            self.player.play()
            self.note("继续播放")

    def silence(self):
        if self.channel == "speech":
            self.channel = ""
            self.player.stop()
            self.player.setSource(QUrl())
        self.cancel("speech")
        self.queue.clear()
        self.ready.clear()
        self.reading = self.stream = None

    def stop(self):
        self.channel = ""
        self.player.stop()
        self.player.setSource(QUrl())
        self.silence()
        self.cancel("song")
        if "lab" in self.jobs:
            self.cancel("lab")
            self.w.studio.workshop.note.setText("已停止试听")
        if hasattr(self.w, "music"):
            self.w.music.suspended = True
        self.exit_loop()
        self.note("已停止")

    def discard(self):
        self.end(True)
        self.cancel("asr")
        self.stop()
        if self.draft:
            self.w.chat.edit.clear()
        self.clear_draft()

    def clear_draft(self):
        if self.channel == "draft":
            self.channel = ""
            self.player.stop()
            self.player.setSource(QUrl())
        if self.draft:
            shutil.rmtree(self.draft.parent, ignore_errors=True)
        self.draft = None
        self.voice = False

    def reset(self):
        self.discard()
        self.w.studio.workshop.clear_samples()
        for key in list(self.jobs):
            self.cancel(key)
        if hasattr(self.w, "music"):
            self.w.music.reset()
        for f in self.files:
            shutil.rmtree(f, ignore_errors=True)
        self.files.clear()

    def eventFilter(self, obj, event):
        if (
            event.type() == QEvent.ApplicationDeactivate
            or obj is self.w
            and event.type() == QEvent.WindowDeactivate
        ) and (self.mic or self.loop):
            self.end(True)
            self.exit_loop()
            self.cancel("asr")
        if event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape and self.busy():
            self.discard()
            return True
        return False

    def device_changed(self):
        if self.mic and self.device not in QMediaDevices.audioInputs():
            self.end(True)
            self.exit_loop()
            self.note("输入设备已断开，请重新选择")

    def record(self):
        if self.mic:
            return
        if self.channel:
            self.player.pause()
        if self.w.job:
            self.w.handle.set()
            self.w.generation += 1
            self.w.controller.finish(self.w.job, "已停止生成", "已停止")
            self.w.job = None
            self.w.refresh()
        if self.w.chat.edit.toPlainText().strip() and not self.draft:
            self.note("请先完成本轮对话或清空输入")
            self.exit_loop()
            return
        self.w.roam.cancel()
        self.w.music.suspended = True
        self.cancel("asr")
        if self.draft:
            self.w.chat.edit.clear()
        self.clear_draft()
        self.silence()
        if self.channel:
            self.player.pause()
        self.device = next(
            (d for d in QMediaDevices.audioInputs() if d.description() == self.cfg["device"]),
            QMediaDevices.defaultAudioInput(),
        )
        if self.device.isNull():
            self.note("没有麦克风，请连接设备或导入语音")
            self.exit_loop()
            return
        fmt = self.device.preferredFormat()
        F = QAudioFormat.SampleFormat
        self.raw = {F.Int16: "s16le", F.Int32: "s32le", F.Float: "f32le", F.UInt8: "u8"}[
            fmt.sampleFormat()
        ]
        self.params = ["-f", self.raw, "-ar", fmt.sampleRate(), "-ac", fmt.channelCount()]
        self.mic = QAudioSource(self.device, fmt, self)
        self.stream_in = self.mic.start()
        self.data = bytearray()
        self.began = time.monotonic()
        self.last = 0
        self.w.chat.tap.setText("结束")
        self.timer.start(60)
        self.note("录音中 · Esc 取消")
        self.preheat()

    def tick(self):
        if not self.mic:
            return
        if not self.stream_in or self.mic.error().value:
            self.end(True)
            self.exit_loop()
            self.note("设备不可用，请检查麦克风权限")
            return
        part = bytes(self.stream_in.readAll())
        self.data.extend(part)
        level = max(
            (
                self.mic.format().normalizedSampleValue(
                    part[i : i + self.mic.format().bytesPerSample()]
                )
                for i in range(0, len(part) - 4, 64)
            ),
            default=0,
        )
        t = time.monotonic() - self.began
        if level > 0.026:
            self.last = t
        self.note(f"录音中  {t:.1f} 秒   " + ("▮" * int(max(0, level) * 20)) + "   Esc 取消")
        if t >= 59.8 or self.loop and self.last and t - self.last > 0.95:
            self.end()

    def end(self, cancel=False):
        if not self.mic:
            return
        self.timer.stop()
        if not cancel and self.stream_in:
            self.data.extend(bytes(self.stream_in.readAll()))
        self.mic.stop()
        self.mic.deleteLater()
        self.mic = None
        self.w.chat.tap.setText("录音")
        data, self.data = self.data, None
        if cancel:
            self.note("录音已取消")
        if not cancel:
            self.transcribe(None, data, self.params)

    def transcribe(self, path, data=None, params=()):
        if self.mic:
            return
        if self.channel:
            self.player.pause()
        self.silence()
        self.clear_draft()
        self.note("本地转写中…")

        def work(e):
            src = path or e.work / "mic.raw"
            if data is not None:
                src.write_bytes(data)
            return e.recognize(src, params)

        self.start("asr", work, self.transcribed)

    def transcribed(self, result):
        text, confidence, self.draft, clip = result
        buffer = ctypes.create_unicode_buffer(len(text) * 2 + 2)
        if ctypes.windll.kernel32.LCMapStringW(0x804, 0x2000000, text, -1, buffer, len(buffer)):
            text = buffer.value
        for h in self.cfg["hot"].split():
            if h.isascii() and h.isalnum():
                text = re.sub(
                    r"(?<![A-Za-z0-9])" + re.escape(h) + r"(?![A-Za-z0-9])", h, text, flags=re.I
                )
        self.voice = True
        self.w.go(0)
        if self.w.chat.edit.toPlainText().strip():
            self.clear_draft()
            self.exit_loop()
            self.note("已保留正在编辑的文字，请清空后再转写")
            return
        self.w.chat.edit.setPlainText(text)
        self.note(("可能削波 · " if clip else "") + "已转写 · 请核对后发送，取消将删除临时音频")
        if self.loop:
            from core.memory import sensitive
            if (
                clip
                or sensitive(text)
                or confidence < -0.5
                or re.search(
                    "忘|删|记住|更正|改|纠正|清空|以后|不再|别记|其实|不是|设置|撤回", text
                )
                or self.s.cfg["online"] != getattr(self, "loop_online", False)
            ):
                self.exit_loop()
            else:
                self.w.send()

    def exit_loop(self):
        self.loop = False
        self.w.chat.loop.setText("连续对话")

    def continuous(self):
        if self.loop:
            self.discard()
            return
        if confirm(
            self.w, "开启语音对话？停顿后自动发送，回复播完继续录音。在线模式将发送转写文字给当前模型。敏感操作先核对，Esc 退出。"
        ):
            if self.cfg["mode"] < 2:
                self.w.chat.mode.setCurrentIndex(2)
            self.loop_online = self.s.cfg["online"]
            self.loop = True
            self.w.chat.loop.setText("退出对话")
            self.record()

    def route(self, text):
        mode, arg = command(text)
        if mode == "resume" and arg == "继续" and self.channel == "speech":
            if not self.player.isPlaying():
                self.toggle()
            return ""
        if mode == "resume" and arg == "继续" and not self.w.music.current:
            return text
        if mode in ("mute", "voice"):
            self.w.chat.mode.setCurrentIndex(0 if mode == "mute" else 3)
        elif mode == "stop":
            self.stop()
            return arg
        elif mode == "pause":
            self.w.music.suspended = True
            if self.player.isPlaying():
                self.toggle()
        elif mode:
            self.w.music.action(mode, arg)
            if text.startswith("我喜欢") and "，" in text:
                return text.split("，")[0]
        elif m := re.fullmatch("以后讲(.{1,16})的时候尽量打字[。！]?", text):
            if confirm(self.w, "以后涉及该主题时只显示文字？"):
                self.cfg["quiet"] = m[1]
                self.save()
        else:
            return text
        self.exit_loop()
        return ""

    def allowed(self, mid):
        return bool(
            self.s.rows(
                "SELECT 1 FROM messages WHERE cid=? AND id=? AND reusable=1", self.w.cid, mid
            )
        )

    def begin(self, job, voice):
        if self.channel == "audition" or "lab" in self.jobs:
            self.stop()
        self.silence()
        mode = self.cfg["mode"]
        if (
            not (mode == 3 or mode == 2 and voice)
            or job.get("pack", {}).get("archived")
            or not self.allowed(job["source"])
        ):
            return
        if self.cfg["quiet"] and self.cfg["quiet"] in job["text"]:
            return
        if self.channel == "song":
            self.player.pause()
            self.w.music.suspended = True
            self.channel = ""
        self.stream = job["source"]
        self.reading = (self.stream, self.s.state["revision"], job["state"]["current_mood"])
        self.consumed = 0

    def feed(self, text, mid=None):
        if not self.stream or not self.reading:
            return
        if self.reading[1] != self.s.state["revision"] or not self.allowed(self.stream):
            self.silence()
            return
        if mid:
            if not self.allowed(mid):
                self.silence()
                return
            self.reading = (mid, *self.reading[1:])
            self.stream = None
        elif any(c in text for c in ("<", chr(96), "$", "http", "\\[")):
            return
        if mid and any(c in text for c in ("<", chr(96), "$", "http")):
            from core.sound import spoken

            text = text[: self.consumed] + spoken(text[self.consumed :])
        chunks, tail = sentences(text[self.consumed :], bool(mid))
        self.consumed = len(text) - len(tail)
        self.queue.extend(c for c in chunks if re.search(r"\w", c))
        self.pump()

    def read(self, r, full=False):
        if self.mic or not self.allowed(r["id"]):
            self.note("录音中或回复已隔离")
            return
        self.silence()
        self.channel = ""
        self.player.stop()
        rows = self.s.rows("SELECT mood FROM voice_style WHERE mid=?", r["id"])
        self.reading = (r["id"], self.s.state["revision"], rows[0]["mood"] if rows else "NEUTRAL")
        from core.sound import spoken

        text = spoken(r["content"])
        self.queue = [c for c in sentences(text, True)[0] if re.search(r"\w", c)]
        self.pump()

    def pump(self):
        if not self.reading:
            return
        mid, rev, mood = self.reading
        if rev != self.s.state["revision"] or not self.allowed(mid):
            self.silence()
            return
        if self.ready and self.channel != "speech":
            if self.channel or self.mic:
                self.silence()
                return
            self.play(
                self.ready.pop(0), "speech", speed=SPEED.get(mood, 1) if self.cfg.get("expressive") and not self.cfg.get("gsv") and not self.cfg["ref"] and not self.cfg["target"] else 1
            )
        if self.queue and not self.ready and "speech" not in self.jobs:
            chunk = self.queue.pop(0)
            self.start("speech", lambda e: e.speak(chunk, mood), self.buffered)
        elif (
            not self.queue
            and not self.ready
            and not self.channel
            and not self.stream
            and "speech" not in self.jobs
        ):
            self.reading = None
            self.note("语音回复已播完")
            if self.loop:
                self.record()

    def buffered(self, path):
        self.ready.append(path)
        self.pump()
