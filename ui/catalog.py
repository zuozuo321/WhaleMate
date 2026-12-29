"""发现曲目与本地歌曲分开，只有经确认且可解码的文件进入制作流程。"""

import json
import time

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QListWidget,
)

from services import catalog as api
from ui.audio import choose
from ui.common import button, confirm, label, layout


class Catalog(QDialog):
    def __init__(self, music):
        super().__init__(music.w)
        self.m = music
        self.s = music.s
        self.a = music.a
        self.demo = music.w.demo
        self.setWindowTitle("WhaleMate   ·   曲库发现")
        self.resize(820, 620)
        rows = self.s.rows("SELECT value FROM settings WHERE name='catalog21'")
        self.cfg = json.loads(rows[0]["value"]) if rows else {}
        self.cache = self.cfg.get("cache", {})
        self.results = []
        v = layout(self, pad=20)
        v.addWidget(label("曲库发现    /    清唱优先", "title"))
        v.addWidget(
            label(
                "只发送此处的搜索词。候选来自公开目录，清唱标记依据标题，未做听感鉴定。",
                "muted",
                True,
            )
        )
        self.query = QLineEdit(self.cfg.get("q", ""))
        self.query.setPlaceholderText("曲名、歌手或留空发现清唱")
        self.query.setMaxLength(64)
        self.query.returnPressed.connect(self.refresh)
        self.source = QComboBox()
        self.source.addItems(["全部来源", *api.SOURCES])
        self.source.setCurrentText(self.cfg.get("source", "全部来源"))

        def line(*widgets):
            l = layout(h=True, gap=6)
            v.addLayout(l)
            for f in widgets:
                l.addWidget(f)

        self.search = button("联网刷新", self.refresh, "primary")
        self.search.setAutoDefault(False)
        line(self.query, self.source, self.search, button("取消任务", self.cancel))
        self.chat_online = QCheckBox("聊天指定歌名时，自动使用公开音轨（不逐首确认，许可需自行核实）")
        self.chat_online.setChecked(not self.demo and self.a.cfg.get("online_songs", True))
        self.chat_online.setEnabled(not self.demo)
        self.chat_online.toggled.connect(self.toggle_chat)
        line(self.chat_online, button("清除版本授权", self.clear_permissions))
        self.auto = QCheckBox("启动时按上次条件联网刷新（每 6 小时至多一次）")
        self.auto.setChecked(self.cfg.get("auto", False) and not self.demo)
        self.auto.toggled.connect(self.subscribe)
        self.only = QCheckBox("仅清唱候选")
        self.only.toggled.connect(self.render)
        line(self.auto, self.only)
        self.status = label("", "muted", True)
        self.status.setTextFormat(Qt.PlainText)
        v.addWidget(self.status)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.details)
        v.addWidget(self.list, 1)
        self.desc = label("", "tag", True)
        self.desc.setTextFormat(Qt.PlainText)
        v.addWidget(self.desc)
        self.kind = QComboBox()
        self.kind.addItems(["干声", "混音"])
        self.get = button("获取开放音频", self.obtain, "primary")
        line(
            self.kind,
            self.get,
            button("关联授权文件", self.bind),
            button("来源页", self.open_page),
            button("站内搜索", self.open_search),
        )
        self.folder = label("", "muted", True)
        self.folder.setTextFormat(Qt.PlainText)
        v.addWidget(self.folder)
        line(
            button("订阅授权目录", self.pick),
            button("扫描新文件", self.scan),
            button("解除目录", self.unlink),
            button("清空候选", self.clear),
            button("返回曲库", self.hide),
        )
        for b in self.findChildren(type(self.get)):
            b.setAutoDefault(False)
        self.show_folder()
        self.render()
        if self.demo:
            for b in self.findChildren(type(self.get)):
                if b.text() in ("站内搜索", "来源页", "关联授权文件"):
                    b.setEnabled(False)
            self.search.setEnabled(False)
            self.auto.setEnabled(False)
            self.status.setText("课堂空间保持离线，请在日常空间使用联网曲库。")
        else:
            self.status.setText(
                "本地缓存 · " + str(len(self.results)) + " 条。平台拒绝请求时可使用站内搜索。"
            )
            QTimer.singleShot(1200, self.startup)

    def clear_permissions(self):
        if self.demo or not confirm(self, "清除本空间全部网易云版本授权？已导入的歌曲仍可使用。"):
            return
        try:
            (self.a.base / "song_permissions.json").unlink(missing_ok=True)
            self.note("已清除版本授权。")
        except OSError:
            self.note("无法清除，请检查文件写入权限。")

    def toggle_chat(self, enabled):
        self.a.cfg["online_songs"] = enabled
        self.a.save()
        if not enabled:
            self.a.cancel("song")

    def startup(self):
        if self.demo or not self.m.w.isVisible():
            return
        if self.cfg.get("folder"):
            self.scan()
        if self.auto.isChecked() and time.time() - self.cfg.get("last", 0) > 21600:
            self.refresh()

    def save(self):
        self.cfg["cache"] = self.cache
        with self.s.db:
            self.s.run(
                "INSERT OR REPLACE INTO settings VALUES('catalog21',?)",
                json.dumps(self.cfg, ensure_ascii=False),
            )

    def subscribe(self, enabled):
        self.cfg.update(
            auto=enabled and not self.demo,
            q=self.query.text().strip(),
            source=self.source.currentText(),
        )
        self.save()

    def note(self, msg):
        self.status.setText(msg)
        self.m.progress.setText(msg)

    def cancel(self):
        for k in ("catalog", "tracks", "files", "library"):
            self.a.cancel(k)
        self.note("已取消 · 已入库文件保留")

    def clear(self):
        self.a.cancel("catalog")
        self.cache.clear()
        self.save()
        self.render()
        self.note("已清空发现列表")

    def refresh(self):
        if self.demo:
            return
        q = self.query.text().strip()
        source = self.source.currentText()
        sources = (source,) if source in api.SOURCES else api.SOURCES
        self.subscribe(self.auto.isChecked())
        self.cfg["last"] = time.time()
        self.save()
        self.note("正在检索公开曲目…")

        def done(value):
            rows, status = value
            for name in sources:
                if status[name].endswith(" 条"):
                    self.cache[name] = dict(q=q, rows=[r for r in rows if r["source"] == name])
            self.save()
            self.render()
            self.note("   ·   ".join(f"{s} {status[s]}" for s in sources))

        self.a.start("catalog", lambda e: api.discover(q, sources, e), done)

    def render(self, *args):
        self.list.clear()
        q = self.cfg.get("q", "")
        source = self.cfg.get("source", "全部来源")
        items = [
            r
            for name, batch in self.cache.items()
            if source in ("全部来源", name) and batch["q"] == q
            for r in batch["rows"]
            if r["dry"] or not self.only.isChecked()
        ]
        self.results = sorted(
            items,
            key=lambda r: (
                not r["dry"],
                not api.permitted(r),
                q.casefold() not in r["title"].casefold(),
                r["title"],
            ),
        )
        for r in self.results:
            kind = "清唱候选" if r["dry"] else "待核对"
            self.list.addItem(f"{kind}    {r['title']}   ·   {r['artist']}    /    {r['source']}")
        if items:
            self.list.setCurrentRow(0)
        else:
            self.details(-1)
        self.m.browse.setText(f"发现与订阅   {len(items)}")

    def current(self):
        i = self.list.currentRow()
        if i >= 0:
            return self.results[i].copy()

    def details(self, i):
        r = self.current()
        self.get.setEnabled(
            bool(
                r and api.permitted(r) and not self.demo and (r["identity"] or api.safe(r["media"]))
            )
        )
        if not r:
            self.desc.setText("暂无候选。联网刷新或订阅本地授权文件夹。")
            return
        self.kind.setCurrentIndex(0 if r["dry"] else 1)
        self.desc.setText(
            (r["license"] or "未核实改编许可")
            + "  ·  "
            + ("请先核实作者和授权范围" if self.get.isEnabled() else "可查看来源并关联已授权文件")
        )

    def open_page(self):
        if self.demo:
            return
        r = self.current()
        if r and QUrl(r["page"]).scheme() == "https":
            QDesktopServices.openUrl(QUrl(r["page"]))

    def open_search(self):
        if self.demo:
            return
        name = self.source.currentText()
        if name not in api.SOURCES:
            name, ok = QInputDialog.getItem(self, "站内搜索", "平台", list(api.SOURCES), 0, False)
            if not ok:
                return
        QDesktopServices.openUrl(QUrl(api.search_link(name, self.query.text().strip())))

    def approved(self):
        r = self.current()
        if not r:
            return
        r["dry"] = self.kind.currentIndex() == 0
        return r

    def bind(self):
        r = self.approved()
        if not r:
            return
        src = choose(self)
        if src:
            self.a.start(
                "tracks", lambda e: api.inspect_track(e, src, r), lambda song: self.add([song])
            )

    def obtain(self):
        if self.demo:
            return
        r = self.approved()
        if not r or not api.permitted(r):
            return

        def selected(files):
            if not files:
                self.note("没有可用原始音轨，请在来源页核对")
                return
            name = ""
            if r["identity"]:
                name, ok = QInputDialog.getItem(
                    self, "选择音轨", "请选择符合当前音源类型的文件", files, 0, False
                )
                if not ok:
                    return
            self.note("正在获取并核验音频…")
            self.a.start(
                "tracks", lambda e: api.download(e, r, name), lambda song: self.add([song])
            )

        if r["identity"]:
            self.note("正在读取原始音轨目录…")
            self.a.start("files", lambda e: api.archive_files(r), selected)
        else:
            selected(["direct"])

    def add(self, tracks, errors=0):
        rows = self.m.rows()
        known = {x["src"] for x in rows}
        hashes = {x.get("sha256") for x in rows}
        count = 0
        with self.s.db:
            for r in tracks:
                if r["src"] in known or r["sha256"] in hashes:
                    continue
                self.s.run("INSERT INTO songs(body) VALUES(?)", json.dumps(r, ensure_ascii=False))
                hashes.add(r["sha256"])
                count += 1
        if count:
            self.m.search.clear()
            self.m.refresh()
            self.m.list.setCurrentRow(len(self.m.visible) - 1)
        self.note(f"已入库 {count} 首 · 跳过重复 {len(tracks) - count} 首 · 无法读取 {errors} 首")

    def show_folder(self):
        self.folder.setText(
            "自动扫描  ·  " + (self.cfg.get("folder") or "未选择目录，仅扫描指定目录的第一层")
        )

    def pick(self):
        folder = QFileDialog.getExistingDirectory(self, "选择仅存放授权歌曲的文件夹")
        if folder and confirm(
            self,
            "确认此目录内现在及以后放入的音频均有权用于本地转换？每次启动将自动扫描。请勿选择私人录音或混合下载目录。",
        ):
            self.cfg["folder"] = folder
            self.save()
            self.show_folder()
            self.scan()

    def unlink(self):
        self.a.cancel("library")
        self.cfg["folder"] = ""
        self.save()
        self.show_folder()

    def scan(self):
        folder = self.cfg.get("folder")
        if not folder:
            return self.note("请先订阅授权目录")
        known = {x["src"] for x in self.m.rows()}
        self.note("正在扫描授权目录…")
        self.a.start("library", lambda e: api.scan(e, folder, known), lambda pair: self.add(*pair))
