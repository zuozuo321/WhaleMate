"""本地曲库、声音设置与同一播放器的操作入口。"""

import json
import re
import shutil
from pathlib import Path

from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QLineEdit,
    QListWidget,
    QSpinBox,
)

from core.sound import candidates
from services.audio import prune
from ui.audio import choose
from ui.common import box, button, confirm, info, label, layout, scroll


def row(v, *items):
    line = layout(h=True, gap=6)
    v.addLayout(line)
    for i in items:
        line.addWidget(button(*i) if isinstance(i, tuple) else i)
    line.addStretch()


def spin(low, high, value=0, decimal=False):
    b = QDoubleSpinBox() if decimal else QSpinBox()
    b.setRange(low, high)
    b.setValue(value)
    return b


class Studio:
    def __init__(self, w):
        self.w = w
        a = self.a = w.audio
        page, v = box("body", pad=24)
        self.page = scroll(page)
        v.addWidget(label("声音工坊", "title"))
        self.engine = QComboBox()
        self.engine.addItems(["CosyVoice2 · 原音色", "快速回复 · Windows 系统音色", "GPT-SoVITS V5 Turbo · 铭言sir 大肥鱼（非商用）"])
        self.engine.setCurrentIndex(2 if a.cfg.get("gsv") else int(a.cfg.get("fast_voice", False)))
        v.addWidget(self.engine)
        self.engine.currentIndexChanged.connect(self.switch_engine)
        from ui.workshop import Workshop
        self.workshop = Workshop(self, v)
        self.status = label("本地处理 · 默认不录音 · 未设置参考时使用 Windows 语音", "tag", True)
        v.addWidget(self.status)
        card, c = box()
        v.addWidget(card)
        self.fields = {}
        form = QFormLayout()
        c.addLayout(form)
        for k, name in [
            ("root", "可信模型目录"),
            ("gsv_dir", "V5 可信运行目录"),
            ("python", "识别解释器"),
            ("hot", "识别热词"),
            ("prompt", "说话参考逐字稿"),
            ("quiet", "只打字的主题"),
        ]:
            field = self.fields[k] = QLineEdit(a.cfg[k])
            form.addRow(name, field)
        self.device = QComboBox()
        self.device.addItems(
            ["默认麦克风"] + [d.description() for d in QMediaDevices.audioInputs()]
        )
        self.device.setCurrentText(a.cfg["device"])
        form.addRow("输入设备", self.device)
        for k, name, low, high in [
            ("volume", "应用音量 %", 0, 100),
            ("rate", "播放速度 %", 60, 160),
            ("limit", "歌曲缓存 MB", 64, 16384),
        ]:
            field = self.fields[k] = spin(low, high, a.cfg[k])
            form.addRow(name, field)
        row(
            c,
            ("保存设置", self.save, "primary"),
            ("环境检查", self.inspect),
            ("导入语音", self.file),
            ("试录", self.record),
            ("清缓存", self.clear),
        )
        self.report = label("仅指定可信安装目录。检查会运行对应环境的解释器。", "muted", True)
        c.addWidget(self.report)
        self.history = label("本次运行尚无推理记录", "muted", True)
        c.addWidget(self.history)
        card, c = box()
        v.addWidget(card)
        c.addWidget(label("大肥鱼   /   本地音色", "title"))
        self.names = {}
        for k, title in [("ref", "说话"), ("target", "歌唱")]:
            self.names[k] = label("", "muted")
            row(
                c,
                label(title),
                self.names[k],
                ("选择", lambda k=k: self.pick(k)),
                ("试听", lambda k=k: a.play(a.cfg[k])),
                ("移除", lambda k=k: self.set_ref(k, "")),
            )
        self.update()
        row(c, ("试听角色回复", self.sample, "soft"), ("停止", a.stop))
        c.addWidget(
            label(
                "请使用本人有权用于合成的 2–30 秒无伴奏音频。逐字稿可选。未选说话参考时优先复用原大肥鱼歌唱参考，否则使用系统语音。表情由语速与停顿表达。",
                "muted",
                True,
            )
        )
        v.addStretch()

    def switch_engine(self, index):
        self.a.cfg.update(gsv=index == 2, fast_voice=index == 1)
        self.workshop.engine_changed()
        self.a.save()
        self.status.setText("已切换 · " + self.engine.currentText() + " · 下次合成生效")

    def update(self):
        for k, f in self.names.items():
            f.setText(Path(self.a.cfg[k]).name[:24] or "未配置")

    def save(self):
        a = self.a
        for k, f in self.fields.items():
            a.cfg[k] = f.text().strip() if isinstance(f, QLineEdit) else f.value()
        a.cfg["gsv"] = self.engine.currentIndex() == 2
        a.cfg["fast_voice"] = self.engine.currentIndex() == 1
        a.cfg["device"] = self.device.currentText() if self.device.currentIndex() else ""
        a.save()
        a.output.setVolume(a.cfg["volume"] / 100)
        a.player.setPlaybackRate(a.cfg["rate"] / 100)
        a.note("声音设置已保存")

    def inspect(self):
        self.save()
        self.report.setText("正在离线检查…")
        self.a.start("inspect", lambda e: e.inspect(), self.report.setText)

    def pick(self, k):
        path = choose(self.w)
        if path and confirm(self.w, "确认有权用该音色进行本地合成？"):

            def check(e):
                if not 2 <= e.probe(path) <= 30:
                    raise ValueError("请选择 2–30 秒的音色")
                return path

            self.a.start("ref", check, lambda p: self.set_ref(k, p))

    def set_ref(self, k, p):
        self.a.stop()
        self.a.cfg[k] = p
        if k == "ref":
            self.fields["prompt"].clear()
            self.a.cfg["prompt"] = ""
        if k == "target":
            self.w.music.select_style()
        self.a.save()
        self.update()

    def sample(self):
        self.save()
        self.a.stop()
        self.a.start(
            "speech", lambda e: e.speak("你好，今天想聊一聊什么呢？", "CURIOUS"), self.a.play
        )

    def clear(self):
        if confirm(self.w, "删除此空间全部制作缓存？原曲和导出文件保留。"):
            self.a.reset()
            prune(self.a.base / "tracks", 0)
            self.a.note("已清理")

    def file(self):
        if self.w.chat.edit.toPlainText().strip():
            info(self.w, "请先处理聊天草稿")
            return
        path = choose(self.w)
        if path:
            self.a.transcribe(path)

    def record(self):
        self.save()
        self.w.go(0)
        self.a.record()


class Music:
    def __init__(self, w):
        self.w = w
        self.a = w.audio
        self.s = w.store
        page, v = box("body", pad=22)
        self.page = scroll(page)
        self.browse = button("发现与订阅", lambda: self.catalog.show(), "primary")
        row(
            v,
            label("音乐   /   本地曲库", "title"),
            self.browse,
            button("曲目来源", self.provenance),
        )
        self.progress = label("先选择有权使用的音源，再到声音设置指定歌唱音色。", "tag", True)
        v.addWidget(self.progress)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索曲名、别名、标签")
        self.kind = QComboBox()
        self.kind.addItems(["混音", "干声", "分轨"])
        row(
            v,
            self.search,
            self.kind,
            ("导入", self.add, "primary"),
            ("试听原曲", self.preview),
            ("移除", self.remove),
        )
        self.list = QListWidget()
        self.list.setMinimumHeight(115)
        v.addWidget(self.list)
        self.list.currentRowChanged.connect(self.load)
        self.search.textChanged.connect(self.refresh)
        card, c = box()
        v.addWidget(card)
        self.fields = {}
        for keys in [
            [("title", "曲名"), ("version", "版本")],
            [("alias", "别名"), ("tags", "标签")],
        ]:
            items = []
            for k, title in keys:
                f = self.fields[k] = QLineEdit()
                items.extend([label(title), f])
            row(c, *items)
        for keys in [
            [("start", "起始秒"), ("end", "结束秒")],
            [("cs", "副歌起"), ("ce", "副歌止")],
        ]:
            items = []
            for k, title in keys:
                f = self.fields[k] = spin(0, 14400, 0, True)
                items.extend([label(title), f])
            row(c, *items)
        self.track_type = QComboBox()
        self.track_type.addItems(["干声", "混音", "分轨"])
        row(c, label("音源类型"), self.track_type, label("核对是否有伴奏后保存", "muted"))
        self.fields["shift"] = spin(-12, 12)
        self.fields["steps"] = spin(5, 60, 20)
        self.fields["level"] = spin(0, 180, 100)
        row(
            c,
            label("半音"),
            self.fields["shift"],
            label("步数"),
            self.fields["steps"],
            label("人声 %"),
            self.fields["level"],
        )
        row(
            c,
            ("保存", self.save),
            ("制作选段", self.make, "primary"),
            ("副歌", lambda: self.make("chorus")),
            ("整首", lambda: self.make("full")),
            ("重制", lambda: self.make(force=True)),
            ("取消", self.cancel),
        )
        card, c = box()
        v.addWidget(card)
        self.style = QComboBox()
        self.style.addItems(["微信版常规 · 自动音高 / 50 步", "桌面版 · 原调 / 自选步数"])
        self.style.setCurrentIndex(self.a.cfg.get("sing_style", 0))
        self.gain = spin(0, 150, 38 if self.legacy() else 55)
        row(c, label("翻唱方式"), self.style)
        self.style.currentIndexChanged.connect(self.select_style)
        self.show_style()
        row(
            c,
            label("伴奏 %"),
            self.gain,
            ("重混", self.remix),
            ("清唱", lambda: self.listen(0)),
            ("混音", lambda: self.listen(1)),
            ("暂停 / 继续", self.a.toggle),
        )
        row(
            c,
            ("停止", self.a.stop),
            ("重播", lambda: self.listen(self.track, 0)),
            ("另存为", self.export),
            ("删除成品", self.delete),
            ("返回聊天", lambda: w.go(0)),
        )
        self.reset()
        self.refresh()
        from ui.catalog import Catalog

        self.catalog = Catalog(self)

    def provenance(self):
        r = self.selected()
        if r:
            info(
                self.w,
                "\n".join(
                    [
                        r["title"],
                        r.get("version", ""),
                        r.get("origin") or "本地导入",
                        r.get("license") or "本地导入 · 许可未核实",
                        r.get("original", ""),
                    ]
                ),
            )

    def legacy(self):
        return self.style.currentIndex() == 0 and bool(self.a.cfg.get("target"))

    def show_style(self):
        for k in ("steps", "shift", "level"):
            self.fields[k].setEnabled(not self.legacy())
        if self.legacy():
            for k, v in (("steps", 50), ("shift", 0), ("level", 100)):
                self.fields[k].setValue(v)
        self.style.setItemText(
            0,
            "微信版常规 · 自动音高 / 50 步"
            if self.a.cfg.get("target")
            else "未设歌唱参考 · 使用桌面参数",
        )
        self.style.setToolTip(
            "微信版使用整段自动音高和 0.85 引导系数。未设置角色音色时回退桌面版。"
        )

    def select_style(self, *args):
        self.a.stop()
        self.a.cfg["sing_style"] = self.style.currentIndex()
        self.a.save()
        self.reset()
        self.gain.setValue(38 if self.legacy() else 55)
        self.load(self.list.currentRow())
        self.show_style()
        self.progress.setText("已切换。重新点歌或制作后生效，旧成品不会自动替换。")

    def reset(self):
        self.suspended = False
        self.saved = -1
        self.current = None
        self.paths = None
        self.position = 0
        self.track = 1
        self.previous = None
        self.found_rows = []
        self.w.chat.findings.hide()
        self.progress.setText("本地制作 · 原文件保持不变")
        if hasattr(self.w.chat, "songcard"):
            self.w.chat.songcard.hide()

    def remember(self):
        if not self.current or self.saved == self.position // 1000:
            return
        self.saved = self.position // 1000
        with self.s.db:
            self.s.run(
                "INSERT OR REPLACE INTO music_session VALUES(?,?,?,?)",
                self.w.cid,
                self.current["id"],
                self.position,
                json.dumps([self.bounds, self.track, self.gain.value(), self.legacy()]),
            )

    def restore(self):
        rows = self.s.rows("SELECT * FROM music_session WHERE cid=?", self.w.cid)
        if not rows:
            return
        item = rows[0]
        self.current = next((r for r in self.rows() if r["id"] == item["song"]), None)
        if self.current:
            self.bounds = (
                self.current["start"],
                min(self.current["end"], self.current["duration"]),
            )
            if saved := json.loads(item["playback"]):
                self.bounds, self.track, gain = saved[:3]
                old_legacy = saved[3] if len(saved) > 3 else False
                self.gain.setValue(
                    gain if old_legacy == self.legacy() else (38 if self.legacy() else 55)
                )
            self.position = item["position"]
            self.progress.setText(
                "上次播放 · " + self.current["title"] + "   说“继续刚才那首”可检查缓存并接续"
            )

    def rows(self):
        return [dict(json.loads(r["body"]), id=r["id"]) for r in self.s.rows("SELECT * FROM songs")]

    def refresh(self, *args):
        q = self.search.text().strip().casefold()
        self.list.clear()
        self.visible = [
            r
            for r in self.rows()
            if q in " ".join(r[k] for k in ("title", "alias", "tags", "version")).casefold()
        ]
        for r in self.visible:
            self.list.addItem(
                f"#{r['id']}    {r['title']}    {r['version']}   ·   {r['type']}    {r['duration']:.1f} 秒"
            )
        if self.visible:
            self.list.setCurrentRow(0)

    def selected(self):
        i = self.list.currentRow()
        return self.visible[i] if 0 <= i < len(self.visible) else None

    def load(self, i):
        if i < 0:
            return
        r = self.visible[i]
        self.track_type.setCurrentText(r["type"])
        self.track_type.setEnabled(not r.get("bed"))
        for k, f in self.fields.items():
            if isinstance(f, QLineEdit):
                f.setText(r[k])
            else:
                f.setValue(r[k])
        self.show_style()

    def add(self):
        src = choose(self.w)
        if not src:
            return
        kind = self.kind.currentText()
        bed = choose(self.w) if kind == "分轨" else ""
        if kind == "分轨" and not bed:
            return
        if any(r["src"] == src and r["bed"] == bed for r in self.rows()):
            info(self.w, "该文件已在曲库")
            return
        def inspect(e):
            d = e.probe(src)
            if bed and abs(e.probe(bed) - d) > 0.15:
                raise ValueError("两轨长度不一致")
            return dict(
                src=src,
                bed=bed,
                type=kind,
                duration=d,
                title=Path(src).stem,
                version="",
                alias="",
                tags="",
                start=0,
                end=min(25, d),
                cs=0,
                ce=0,
                shift=0,
                steps=20,
                level=100,
                authorized=True,
            )

        def added(r):
            with self.s.db:
                self.s.run("INSERT INTO songs(body) VALUES(?)", json.dumps(r))
            self.search.clear()
            self.refresh()
            self.list.setCurrentRow(len(self.visible) - 1)
            self.progress.setText("已导入 · 请确认片段范围")

        self.progress.setText("正在检查音轨…")
        self.a.start("import", inspect, added)

    def save(self):
        r = self.selected()
        if not r:
            return
        values = {
            k: f.text().strip() if isinstance(f, QLineEdit) else f.value()
            for k, f in self.fields.items()
        }
        if not values["title"]:
            return
        if not r.get("bed"):
            if self.track_type.currentText() == "分轨":
                info(self.w, "请用分轨模式另行导入双轨文件")
                return
            r["type"] = self.track_type.currentText()
        if self.legacy():
            for field in ("steps", "level", "shift"):
                values.pop(field, None)
        r.update(values)
        with self.s.db:
            self.s.run("UPDATE songs SET body=? WHERE id=?", json.dumps(r), r["id"])
        self.list.item(self.list.currentRow()).setText(
            f"#{r['id']}   {r['title']}   {r['version']} · {r['type']}   {r['duration']:.1f} 秒"
        )
        return r.copy()

    def remove(self):
        r = self.selected()
        if r and confirm(self.w, "从曲库移除？原文件保留。"):
            self.a.stop()
            self.reset()
            with self.s.db:
                self.s.run("DELETE FROM songs WHERE id=?", r["id"])
            self.refresh()

    def preview(self):
        if r := self.selected():
            self.a.play(r["src"])

    def cancel(self):
        self.a.stop()
        self.progress.setText("制作已取消")

    def make(self, mode="", force=False, song=None, start=None, dry=False):
        r = song or self.save()
        if not r or not r.get("authorized"):
            self.progress.setText("请先导入并选择授权音源")
            return
        lo, hi = r["start"], min(r["duration"], r["end"])
        if mode == "full":
            lo, hi = 0, r["duration"]
        if mode == "chorus":
            lo, hi = r["cs"], r["ce"]
            if hi <= lo:
                self.w.go(4)
                self.progress.setText("请先标记副歌起止秒数并保存")
                return
        if start is not None:
            lo, hi = start, min(start + 25, r["duration"])
        if self.current and self.current["id"] != r["id"]:
            self.previous = self.current
        self.saved = -1
        self.current = r
        self.bounds = lo, hi
        self.paths = None
        self.position = 0
        self.track = 0 if dry else 1
        self.produce(force, auto=bool(song and not mode and start is None and lo == 0 and hi <= 25))

    def produce(self, force=False, auto=False):
        a = self.a
        if a.channel == "song":
            a.player.pause()
        self.suspended = False
        r = self.current.copy()
        lo, hi = self.bounds
        gain = self.gain.value()
        voice = (
            "大肥鱼 · 微信版"
            if self.legacy()
            else ("大肥鱼 · 桌面版" if a.cfg.get("target") else "系统合成音色")
        )
        self.caption = f"《{r['title']}》 · {voice} · {hi - lo:.1f} 秒"
        self.progress.setText(self.caption + " · 排队中")
        self.w.chat.songcard.show()
        self.w.chat.songtitle.setText(self.caption)
        a.note("找到啦，正在准备这一段。")

        def done(result):
            pair, self.bounds = result
            self.paths = pair
            if self.bounds[0] != lo:
                self.caption = (
                    f"《{r['title']}》 · {voice} · {self.bounds[0]:.0f}–{self.bounds[1]:.0f} 秒"
                )
                self.w.chat.songtitle.setText(self.caption)
            self.progress.setText(
                self.caption + " · 已完成" + (" · 仅清唱" if pair[0] == pair[1] else "")
            )
            self.a.note(self.progress.text())
            if (
                not self.suspended
                and not a.mic
                and not a.loop
                and not a.reading
                and a.channel in ("", "song")
            ):
                self.listen(self.track)

        a.start("song", lambda e: e.make_preview(r, lo, hi, gain, force, auto), done)

    def listen(self, index, pos=None):
        if not self.paths:
            self.a.note("请先完成制作")
            return
        self.suspended = False
        self.track = index
        self.a.play(self.paths[index], "song", self.position if pos is None else pos)

    def remix(self):
        if self.current:
            self.track = 1
            self.produce()

    def export(self):
        if not self.paths or not self.paths[self.track].is_file():
            self.progress.setText("请先制作或重新生成")
            return
        dest = QFileDialog.getSaveFileName(self.w, "导出成品", "WhaleMate.wav", "WAV (*.wav)")[0]
        if dest and not Path(dest).exists():
            shutil.copyfile(self.paths[self.track], dest)
        elif dest:
            info(self.w, "为保护原文件，请选用新文件名")

    def delete(self):
        if self.paths and confirm(self.w, "删除当前制作的清唱和混音副本？"):
            self.a.stop()
            for path in self.paths:
                path.unlink(missing_ok=True)
            self.reset()

    def open_results(self):
        from PySide6.QtWidgets import QInputDialog
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl

        names = [
            f"{i + 1}. {r['title']} · {r['artist']} / {r['source']}"
            for i, r in enumerate(self.found_rows)
        ]
        selected, ok = QInputDialog.getItem(
            self.w, "可浏览的候选页面", "选择曲目后在浏览器打开来源页", names, 0, False
        )
        if ok and selected in names:
            page = QUrl(self.found_rows[names.index(selected)]["page"])
            if page.scheme() == "https":
                QDesktopServices.openUrl(page)

    def request(self, title, text):
        from services.request_song import resolve, local

        self.w.chat.findings.hide()
        self.found_rows = []
        rows = local(self.rows(), title)
        self.a.stop()
        self.suspended = False
        if len(rows) > 1:
            dry = [r for r in rows if r["type"] in ("干声", "分轨")]
            if len(dry) == 1:
                rows = dry
        if len(rows) > 1:
            self.a.note("有多个同名版本，请指定歌手或在曲库中选择。")
            return
        if rows:
            self.perform(rows[0], text)
            return
        if self.w.demo or not self.a.cfg.get("online_songs", True):
            self.a.note("当前仅查本地曲库，未找到这首歌。")
            return
        self.w.chat.songcard.hide()
        self.a.note(f"正在网上找《{title}》…")

        def found(result):
            track, msg, remote = result
            if not track:
                self.found_rows = remote[:30]
                self.w.chat.findings.setVisible(bool(self.found_rows))
                self.a.note(f"《{title}》{msg}")
                return
            exists = next(
                (
                    r
                    for r in self.rows()
                    if r.get("sha256") == track["sha256"] and Path(r["src"]).is_file()
                ),
                None,
            )
            if not exists:
                with self.s.db:
                    track["id"] = self.s.run(
                        "INSERT INTO songs(body) VALUES(?)", json.dumps(track, ensure_ascii=False)
                    ).lastrowid
                self.refresh()
            if self.suspended or self.a.mic or self.a.draft:
                self.a.note(f"《{title}》已入库，重新点歌即可播放。")
                return
            self.perform(exists or track, text)

        self.a.start("song", lambda engine: resolve(engine, title), found)

    def perform(self, r, text):
        mode = (
            "chorus"
            if "副歌" in text
            else ""
            if re.search("一段|唱段|片段|试听|几句|一句", text)
            else "full"
        )
        if mode == "chorus" and r["ce"] <= r["cs"]:
            self.a.note("已找到歌曲，但没有可靠的副歌标记。可以说“唱一段《" + r["title"] + "》”。")
            return
        minutes = re.search(r"从(一|两|二|三|\d+)分", text)
        start = (
            60 * int({"一": "1", "两": "2", "二": "2", "三": "3"}.get(minutes[1], minutes[1]))
            if minutes
            else None
        )
        self.make(mode, song=r, start=start, dry="清唱" in text)

    def action(self, mode, text):
        from services.request_song import parse_title

        if mode in ("make", "full") and (title := parse_title(text)):
            self.request(title, text)
            return
        rows = self.rows()
        r = self.current
        if mode == "resume" and text == "继续" and self.a.channel != "song":
            if not confirm(self.w, "继续上次的歌曲？选择否将保留当前聊天主题。"):
                return
        if mode == "resume" and r and not self.paths:
            self.produce()
            return
        if mode == "resume" and r and self.paths:
            self.listen(self.track)
            return
        if mode == "gain" and r:
            self.gain.setValue(self.gain.value() + (10 if "大" in text else -10))
            self.remix()
            return
        if mode == "full" and r:
            self.make("full", song=r)
            return
        if mode == "prev":
            hits = [self.previous] if self.previous else []
        elif mode == "next":
            hits = [x for x in rows if not r or x["id"] != r["id"]][:1]
        elif r and text in (
            "只听副歌",
            "清唱",
            "继续刚才那首",
            "继续播放",
            "继续唱",
            "从刚才那里继续",
            "继续",
        ):
            if text == "清唱" and self.paths:
                self.listen(0)
                return
            hits = [r]
        elif r and text.startswith("从"):
            hits = [r]
        elif mode in ("gain", "resume", "full"):
            hits = []
        else:
            hits = candidates(rows, text)
        if len(hits) > 1 and len({x["title"] for x in hits}) == 1:
            dry = [x for x in hits if x["type"] in ("干声", "分轨")]
            if len(dry) == 1:
                hits = dry
        if len(hits) != 1:
            self.w.go(4)
            self.search.clear()
            self.progress.setText(
                "请从曲库选择 · " + "、".join(x["title"] for x in hits[:5])
                if hits
                else "没有找到唯一目标，请导入或选择歌曲和片段"
            )
            return
        m = re.search(r"从(一|两|二|三|\d+)分", text)
        start = (
            60 * int({"一": "1", "两": "2", "二": "2", "三": "3"}.get(m[1], m[1])) if m else None
        )
        self.make("chorus" if "副歌" in text else "", song=hits[0], start=start, dry="清唱" in text)
