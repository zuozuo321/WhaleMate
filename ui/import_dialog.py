"""导入对话框。读取、预览、确认写入三个步骤分开。"""

import csv
import subprocess
import sqlite3
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QTabWidget,
)

from core import wechat_import as wx
from ui.common import button, confirm, info, label, layout


class ImportDialog(QDialog):
    def __init__(self, page):
        super().__init__(page)
        self.page, self.s = page, page.s
        self.setWindowTitle("从微信导入回忆")
        self.resize(800, 640)
        self.rows = []
        self.filtered = []
        self.items = []
        v = layout(self, pad=22)
        v.addWidget(label("导入微信聊天", "title"))
        v.addWidget(
            label(
                "仅在本机解析。导入原文只供回看，勾选的记忆可在以后联网聊天时发给模型。",
                "muted",
                True,
            )
        )
        row = layout(h=True)
        v.addLayout(row)
        row.addWidget(button("读取旧大肥鱼", self.old, "primary"))
        row.addWidget(button("微信截图", self.screenshot, "soft"))
        row.addWidget(button("选择文件", self.open_file, "soft"))
        row.addWidget(button("粘贴聊天", self.paste, "soft"))
        row.addStretch()
        row.addWidget(button("撤销导入", self.undo))
        roles = layout(h=True)
        v.addLayout(roles)
        self.me, self.bot = QComboBox(), QComboBox()
        for title, field in [("我", self.me), ("大肥鱼", self.bot)]:
            roles.addWidget(label(title))
            roles.addWidget(field, 1)
            field.currentIndexChanged.connect(self.preview)
        self.tabs = QTabWidget()
        self.history = QPlainTextEdit()
        self.history.setReadOnly(True)
        self.history.setPlaceholderText(
            "选择旧机器人中的一个会话，或导入 TXT、CSV、JSON、JSONL。\n\n粘贴示例\n我：我正在学习 Python\n大肥鱼：学到哪一章啦？"
        )
        self.facts = QListWidget()
        self.tabs.addTab(self.history, "聊天预览")
        self.tabs.addTab(self.facts, "长期记忆")
        v.addWidget(self.tabs, 1)
        self.note = label("先选择来源，再核对双方昵称。只支持双人聊天。", "muted", True)
        v.addWidget(self.note)
        foot = layout(h=True)
        v.addLayout(foot)
        foot.addWidget(button("全选可用记忆", lambda: self.check(True)))
        foot.addWidget(button("仅保存聊天", lambda: self.check(False)))
        foot.addStretch()
        foot.addWidget(button("取消", self.reject))
        self.submit = button("确认导入", self.apply, "primary")
        self.submit.setEnabled(False)
        foot.addWidget(self.submit)
        self.facts.itemChanged.connect(self.counted)

    def screenshot(self):
        from core.screenshot import recognize

        file, _ = QFileDialog.getOpenFileName(
            self, "选择浅色微信双人聊天截图", "", "截图 (*.png *.jpg *.jpeg *.bmp)"
        )
        if not file:
            return
        try:
            text = recognize(file)
            if not text:
                raise ValueError
            text, ok = QInputDialog.getMultiLineText(
                self, "核对截图文字", "请核对昵称、错字和遗漏。仅识别文字气泡。", text
            )
            if ok:
                self.populate(wx.parse(text))
        except (OSError, ValueError, subprocess.SubprocessError):
            info(self, "识别失败。请检查 Windows 中文 OCR，使用清晰的浅色微信截图，或粘贴聊天。")

    def old(self):
        path = Path(self.page.w.audio.cfg["root"]) / "xiaoqi5_memory.sqlite3"
        if not path.is_file():
            info(self, "未找到旧机器人记录库，请手动选择 xiaoqi5_memory.sqlite3。")
            self.open_file()
            return
        self.load(path)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择单个双人聊天文件或旧机器人库",
            "",
            "聊天记录 (*.txt *.csv *.json *.jsonl *.sqlite3 *.sqlite *.db)",
        )
        if path:
            self.load(Path(path))

    def load(self, path):
        try:
            if path.suffix.lower() in wx.DATABASE:
                chats = wx.legacy(path)
                if not chats:
                    raise ValueError("没有找到会话")
                names = [f"{i + 1}  ·  {name}  ({n} 条)" for i, (name, n) in enumerate(chats)]
                name, ok = QInputDialog.getItem(
                    self, "旧大肥鱼", "仅选择你和大肥鱼的会话", names, 0, False
                )
                if not ok:
                    return
                rows = wx.legacy(path, chats[names.index(name)][0])
            else:
                rows = wx.load(path)
            self.populate(rows)
        except (OSError, sqlite3.Error, csv.Error, ValueError, TypeError, RecursionError):
            info(
                self,
                "文件不可读、格式不匹配或超过限制。请选旧机器人库或明文双人记录，每次最多 5000 条，文本文件最多 8 MB。",
            )

    def paste(self):
        text, ok = QInputDialog.getMultiLineText(self, "粘贴聊天", "每行一条，例如  我：我喜欢蓝色")
        if ok:
            try:
                self.populate(wx.parse(text))
            except ValueError as exc:
                info(self, str(exc))

    def populate(self, rows):
        self.rows = rows
        names = list(dict.fromkeys(r.sender for r in rows))
        if len(names) == 1:
            names.append("assistant" if names[0] in ("user", "我", "自己", "me") else "user")
        for field, aliases in [
            (self.me, ("user", "我", "自己", "me")),
            (self.bot, ("assistant", "大肥鱼", "肥鱼", "WhaleMate")),
        ]:
            field.blockSignals(True)
            field.clear()
            field.addItems(["请选择"] + names)
            field.setCurrentIndex(next((names.index(n) + 1 for n in aliases if n in names), 0))
            field.blockSignals(False)
        self.tabs.setCurrentIndex(0)
        self.preview()

    def preview(self):
        self.facts.blockSignals(True)
        self.facts.clear()
        self.facts.blockSignals(False)
        self.history.clear()
        self.items = []
        self.filtered = []
        self.submit.setEnabled(False)
        if (
            not self.me.currentIndex()
            or not self.bot.currentIndex()
            or self.me.currentText() == self.bot.currentText()
        ):
            self.note.setText("请分别选择你与大肥鱼的昵称，其他发言人会被跳过。")
            return
        self.filtered = wx.preview(self.rows, self.me.currentText(), self.bot.currentText())
        lines = []
        for role, text, stamp in self.filtered:
            date = datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M  ") if stamp else ""
            lines.append(date + ("我" if role == "user" else "大肥鱼") + "    " + text)
        self.history.setPlainText("\n\n".join(lines))
        self.items = wx.candidates(self.filtered)
        protected = wx.known(self.s)
        # 历史里有遗忘要求时，不替用户重新勾选旧事实。
        cautious = any(
            r.sender == self.me.currentText()
            and (wx.retrieval.FORGET.match(r.text.strip()) or wx.retrieval.BAN.search(r.text))
            for r in self.rows
        )
        for i, fact in self.items:
            blocked = fact["subject"] in protected or not self.s.cfg["memory"]
            prefix = (
                ("已有记录，跳过" if self.s.cfg["memory"] else "记忆已关闭")
                if blocked
                else ("手动选取" if fact["category"] == "明确要求" else fact["category"])
            )
            item = QListWidgetItem(prefix + "   ·   " + fact["content"])
            if blocked:
                item.setFlags(Qt.NoItemFlags)
            else:
                item.setCheckState(
                    Qt.Checked
                    if not cautious and fact["category"] not in ("近期事件", "明确要求")
                    else Qt.Unchecked
                )

            self.facts.addItem(item)
        self.tabs.setTabText(1, f"长期记忆  {len(self.items)}" + (" · 需手选" if cautious else ""))
        self.submit.setEnabled(bool(lines))
        self.counted()

    def check(self, on):
        self.tabs.setCurrentIndex(1)
        self.facts.blockSignals(True)
        for i in range(self.facts.count()):
            item = self.facts.item(i)
            if item.flags() & Qt.ItemIsEnabled:
                item.setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.facts.blockSignals(False)
        self.counted()

    def chosen(self):
        return {
            fact["subject"]
            for i, (_, fact) in enumerate(self.items)
            if self.facts.item(i).checkState() == Qt.Checked
        }

    def counted(self):
        n = len(self.filtered)
        self.note.setText(
            f"将核对 {n} 条消息，跳过 {len(self.rows) - n} 条，已勾选 {len(self.chosen())} 条记忆。重复记录自动跳过。"
        )

    def apply(self):
        chosen = self.chosen()
        if not confirm(
            self,
            f"保存当前预览的 {len(self.filtered)} 条消息及勾选的 {len(chosen)} 条记忆？请先确认身份和隐私内容。",
        ):
            return
        try:
            cid, n, count = wx.save(self.s, self.filtered, chosen)
        except (sqlite3.Error, OSError, ValueError):
            info(self, "导入失败，请检查数据库、磁盘空间或消息格式。")
            return
        if not cid:
            info(self, "这些消息已经导入，没有重复写入。")
            return
        self.page.changed()
        self.accept()
        info(self.page, f"新增 {n} 条聊天和 {count} 条记忆。可在聊天列表的「微信回忆」中查看原文。")

    def undo(self):
        batches = wx.batches(self.s)
        if not batches:
            info(self, "没有可以撤销的批次。")
            return
        names = [f"{b['title']}  ·  {b['n']} 条  #{b['cid']}" for b in batches]
        name, ok = QInputDialog.getItem(self, "撤销导入", "选择导入批次", names, 0, False)
        if ok and confirm(self, "删除本批导入消息和仍关联的导入记忆？保留后来发送的消息。"):
            cid = batches[names.index(name)]["cid"]
            try:
                wx.undo(self.s, cid)
            except (sqlite3.Error, OSError):
                info(self, "撤销失败，请检查数据库状态。")
                return
            w = self.page.w
            if not self.s.rows("SELECT 1 FROM conversations WHERE id=?", w.cid):
                w.cancel()
                w.chat.edit.clear()
                w.cid = self.s.chats()[0]["id"]
                w.music.restore()
            self.page.changed()
            self.accept()
