import json
from datetime import datetime

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSizePolicy,
    QTabWidget,
    QWidget,
)

from core import points
from core.strength import losses
from database import archive
from ui.common import box, button, clear, confirm, info, label, layout, scroll


def stamp(t):
    return datetime.fromtimestamp(t).strftime("%m/%d %H:%M")


def references(w):
    if not w.last:
        return
    row = w.store.rows("SELECT context FROM turns WHERE source=?", w.last["id"])
    pack = json.loads(row[0]["context"]) if row else {}
    dlg = QDialog(w)
    dlg.setWindowTitle("本轮记忆  ·  实际提供的资料")
    dlg.resize(570, 475)
    v = layout(dlg, pad=20)
    v.addWidget(label("本轮记忆", "title"))
    lines = [
        "常驻摘要    "
        + ("已压缩" if pack.get("compressed") else "未压缩")
        + f"    {pack.get('total', 0)} 条",
        pack.get("resident") or "无",
        "",
        "相关经历与事实",
        pack.get("related") or "无",
        "",
        "按需查档",
        pack.get("archived") or "未使用",
        "",
        "历史依据",
        pack.get("trace") or "无",
        "",
    ]
    for h in pack.get("hits", []):
        lines.append(
            f"#{h['id']}  {h['level']}   相关 {h['R']:.2f}  综合 {h['score']:.2f}   {h['content']}"
        )
    text = QPlainTextEdit()
    text.setReadOnly(True)
    text.setPlainText("\n".join(lines))
    v.addWidget(text)
    v.addWidget(button("关闭", dlg.accept, "primary"), 0, Qt.AlignRight)
    dlg.exec()


class Spark(QWidget):
    def __init__(self, values):
        super().__init__()
        self.setFixedHeight(92)
        self.values = values

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y = lambda v: 80 - 0.7 * v
        for v in (25, 85):
            p.setPen(QPen(QColor("#cbdcf0"), 1, Qt.DashLine))
            p.drawLine(30, int(y(v)), self.width(), int(y(v)))
            p.setPen(QColor("#6782a1"))
            p.drawText(0, int(y(v)) + 4, str(v))
        prev = None
        for i, v in enumerate(self.values):
            pt = QPointF(33 + i * (self.width() - 45) / max(len(self.values) - 1, 1), y(v))
            p.setPen(QPen(QColor("#5387f6"), 2))
            if prev:
                p.drawLine(prev, pt)
            p.setBrush(QColor("#5387f6"))
            p.drawEllipse(pt, 3, 3)
            prev = pt
        p.end()


class Timeline(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.s = w.store
        self.rows = []
        outer = layout(self, pad=16, gap=10)
        header = layout(h=True)
        outer.addLayout(header)
        header.addWidget(label("记忆中心", "title"))
        self.state = label("", "tag")
        header.addWidget(self.state)
        header.addStretch()
        self.status = label("本地整理", "muted")
        self.status.setMaximumWidth(136)
        header.addWidget(self.status)
        header.addWidget(button("漫游一次", w.roam.start, "primary", "redo"))
        header.addWidget(button("取消", w.roam.cancel, "soft"))
        if w.demo:
            row = layout(h=True, gap=6)
            outer.addLayout(row)
            row.addWidget(label("虚构时钟", "mint"))
            row.addWidget(button("快进 30 天", lambda: self.advance(30, 0), "soft"))
            row.addWidget(button("模拟新增 100 轮", lambda: self.advance(0, 100), "soft"))
            row.addStretch()
            row.addWidget(button("重置示例", w.settings.reseed, "small"))
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs, 1)
        page, col = box("body", pad=8)
        self.tabs.addTab(page, "经历时间线")
        self.tabs.addTab(w.memory, "精确事实")
        self.logs = QListWidget()
        self.logs.setWordWrap(True)
        self.logs.setStyleSheet("QListWidget::item{padding:12px;border-bottom:1px solid #dee8f4;}")
        self.tabs.addTab(self.logs, "漫游记录")
        self.filter = QComboBox()
        self.filter.addItems(["当前记忆", "永久", "活跃", "归档", "待确认", "已停用"])
        self.query = QLineEdit()
        self.query.setPlaceholderText("搜索主题或摘要")
        bar = layout(h=True)
        col.addLayout(bar)
        bar.addWidget(self.filter)
        bar.addWidget(self.query, 1)
        self.count = label("", "muted")
        bar.addWidget(self.count)
        split = layout(h=True)
        col.addLayout(split, 1)
        self.items = QListWidget()
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items.setStyleSheet(
            "QListWidget::item{padding:12px 7px;border-radius:9px;border-bottom:1px solid #eff4fa;}"
        )
        split.addWidget(self.items, 4)
        frame, self.details = box(pad=15, gap=9)
        split.addWidget(scroll(frame), 6)
        self.details.setAlignment(Qt.AlignTop)
        self.items.currentRowChanged.connect(self.detail)
        self.filter.currentIndexChanged.connect(self.refresh)
        self.query.textChanged.connect(self.refresh)
        self.tabs.currentChanged.connect(self.refresh)
        outer.addWidget(
            label("归档是本地明文，选择归档才手动查阅。关闭记忆后仍可在这里管理。", "muted", True)
        )

    def advance(self, days, turns):
        self.w.cancel()
        self.s.advance(days, turns)
        self.w.refresh()
        self.refresh()

    def refresh(self, *_):
        with self.s.db:
            self.s.maintain()
        self.state.setText(
            stamp(self.s.now()) + f"   第 {self.s.turn} 轮"
            if self.s.cfg["memory"]
            else "记忆已关闭"
        )
        if self.s.archive_error:
            self.status.setText("归档待同步")
        if self.tabs.currentIndex() == 1:
            self.w.memory.refresh()
            return
        if self.tabs.currentIndex() == 2:
            self.logs.clear()
            for r in self.s.rows("SELECT * FROM reviews ORDER BY id DESC"):
                changes = "  ".join(f"#{k} {v:+.2f}" for k, v in json.loads(r["changes"]).items())
                group = QListWidgetItem()
                self.logs.addItem(group)
                card, content = box(pad=16, gap=8)
                top = layout(h=True)
                top.addWidget(
                    label(
                        stamp(r["at"]) + ("   自动整理" if r["automatic"] else "   手动整理"), "sub"
                    )
                )
                top.addStretch()
                top.addWidget(label(f"心情 {r['mood']:+.1f}   关注 {r['attention']:+.1f}", "mint"))
                content.addLayout(top)
                content.addWidget(label(r["note"], wrap=True))
                content.addWidget(label("整理依据", "caption"))
                for pid in json.loads(r["sources"]):
                    item = self.s.rows(
                        "SELECT summary,event_time FROM points WHERE id=? AND enabled AND layer!='归档'",
                        pid,
                    )
                    if item:
                        content.addWidget(
                            label(
                                f"#{pid}    {stamp(item[0]['event_time'])}    {item[0]['summary'][:48]}",
                                wrap=True,
                            )
                        )
                for pid in json.loads(r["created"]):
                    item = self.s.rows(
                        "SELECT summary,trust FROM points WHERE id=? AND enabled AND layer!='归档'",
                        pid,
                    )
                    if item and item[0]["trust"] == "待确认":
                        content.addWidget(label("待确认    " + item[0]["summary"], "tag", True))
                content.addWidget(
                    label(
                        f"结果编号 {r['created']}    强度变化    {changes or '已有这组关联，不重复加分'}",
                        "muted",
                        True,
                    )
                )
                from PySide6.QtCore import QSize

                group.setSizeHint(
                    QSize(0, max(250, content.heightForWidth(max(470, self.width() - 135)) + 34))
                )
                self.logs.setItemWidget(group, card)
            if not self.logs.count():
                self.logs.addItem("还没有可整理的独立经历。漫游不会替你发送消息。")
            return
        selected = self.items.currentItem()
        prior = selected.data(Qt.UserRole) if selected else None
        choice = self.filter.currentText()
        sql = {
            "当前记忆": "enabled AND layer!='归档'",
            "待确认": "enabled AND trust='待确认'",
            "已停用": "NOT enabled",
            "永久": "enabled AND layer='永久'",
            "活跃": "enabled AND layer='活跃' AND trust!='待确认'",
            "归档": "enabled AND layer='归档'",
        }[choice]
        if choice == "归档" and self.s.cfg["memory"]:
            archive.read(self.s)
        allrows = self.s.rows(
            "SELECT * FROM points WHERE " + sql + " ORDER BY event_time DESC,id DESC"
        )
        self.rows = [
            r
            for r in allrows
            if self.query.text().casefold() in (r["summary"] + r["topic"]).casefold()
        ]
        self.count.setText(str(len(self.rows)) + " 条")
        self.items.blockSignals(True)
        self.items.clear()
        idx = 0
        for i, r in enumerate(self.rows):
            score = losses(r, self.s.now(), self.s.turn, self.s.cfg)["current"]
            body = r["summary"]
            badge = "待确认" if r["trust"] == "待确认" else r["layer"]
            item = QListWidgetItem(
                f"{stamp(r['event_time'])}    {badge}   {score:.1f}\n{r['kind']}   {body[:16]}"
                + ("…" if len(body) > 16 else "")
            )
            item.setData(Qt.UserRole, r["id"])
            self.items.addItem(item)
            if prior == r["id"]:
                idx = i
        self.items.setCurrentRow(idx)
        self.items.blockSignals(False)
        self.detail(self.items.currentRow())

    def detail(self, index):
        v = self.details
        clear(v)
        if index < 0 or index >= len(self.rows):
            v.addWidget(label("本组还没有条目。", "muted"))
            return
        r = self.rows[index]
        pid = r["id"]
        loss = losses(r, self.s.now(), self.s.turn, self.s.cfg)
        history = self.s.rows("SELECT * FROM changes WHERE point=? ORDER BY id", pid)
        title = layout(h=True)
        title.addWidget(label(f"#{pid}   {r['topic'][:10]}", "sub"))
        title.addStretch()
        title.addWidget(label(f"{r['layer']}   {loss['current']:.2f}", "tag"))
        v.addLayout(title)

        def line(txt, style="muted"):
            l = label(txt, style, True)
            l.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            l.setTextInteractionFlags(Qt.TextSelectableByMouse)
            v.addWidget(l)

        line(r["summary"], "")
        line(f"{r['trust']}   ·   {r['phase']}   ·   重要度 {r['importance']}/5    {r['result']}")
        cmds = ["置顶" if r["layer"] != "永久" else "取消永久", "确认", "编辑", "禁用", "删除"]
        if r["layer"] == "归档":
            cmds.insert(0, "恢复")
        if r["trust"] == "待确认":
            cmds = ["确认", "驳回", "删除"]
        if not r["enabled"]:
            cmds = ["删除"] if r["trust"] == "已更正" else ["启用", "删除"]
        for i in range(0, len(cmds), 3):
            row = layout(h=True, gap=5)
            for cmd in cmds[i : i + 3]:
                row.addWidget(
                    button(
                        cmd,
                        lambda c=cmd: self.change(r, c),
                        "danger" if cmd in ("驳回", "删除") else "soft",
                    )
                )
            v.addLayout(row)
        line("记忆度变化   ·   每次结算与当前值", "sub")
        v.addWidget(Spark([e["total"] for e in history] + [loss["current"]]))
        init = json.loads(history[0]["detail"])
        line(
            "编码  8"
            + "".join(f"  + {k} {init[k] * w:.2f}" for k, w in zip("EMRI", (25, 12, 15, 30)))
        )
        line(f"当前衰减    时间 {loss['time']:+.2f}    轮次 {loss['turn']:+.2f}")
        for h in history[-4:][::-1]:
            d = json.loads(h["detail"])
            line(
                f"{stamp(h['at'])}   {h['reason']} {h['amount']:+.2f}    时间 {d.get('time', 0):+.2f}   轮次 {d.get('turn', 0):+.2f}"
            )
        line("证据与使用情况", "sub")
        line(f"事件 {stamp(r['event_time'])}   记录 {stamp(r['recorded'])}   修订 {r['rev']}")
        line(f"消息编号 {points.ids(self.s, pid) or '手工录入或原始来源已失效'}")
        links = self.s.rows("SELECT * FROM links WHERE child=? OR parent=?", pid, pid)
        for h in links:
            line(f"#{h['parent']} → #{h['child']}   {h['relation']}  {h['weight']:.2f}")
        if self.w.last:
            ctx = self.s.rows("SELECT context FROM turns WHERE source=?", self.w.last["id"])
            pack = json.loads(ctx[0]["context"]) if ctx else {}
            used = pid in pack.get("covered", []) or any(
                h["id"] == pid for h in pack.get("hits", [])
            )
            line("本轮已提供" if used else "本轮未提供")
        snapshot = json.loads(r["snapshot"])
        if snapshot:
            line(
                f"表达 {snapshot['analysis']['feeling']}    当日背景 {snapshot.get('background', {}).get('value', 0):.3f}"
            )
        else:
            line("没有原始情绪快照")

    def change(self, r, cmd):
        if cmd in ("删除", "驳回", "确认", "禁用") and not confirm(
            self, f"确定{cmd}这条{r['kind']}？将重新检查依赖它的记忆。"
        ):
            return
        text = None
        if cmd == "编辑":
            if r["fact"]:
                self.tabs.setCurrentIndex(1)
                self.w.memory.search.setText(r["summary"])
                return
            text, ok = QInputDialog.getText(self, "编辑记忆", "内容", text=r["summary"])
            if not ok:
                return
        self.w.cancel()
        try:
            points.action(self.s, r["id"], cmd, text)
        except ValueError as e:
            info(self, str(e))
        self.w.refresh()
        self.refresh()
