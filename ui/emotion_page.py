from datetime import datetime, timedelta

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QComboBox, QListWidget, QSizePolicy, QWidget

from core.emotion import current
from ui.common import box, clear, label, layout, scroll
from ui.panel import METRICS


class Chart(QWidget):
    def __init__(self, events, days, now, bars=False):
        super().__init__()
        self.setMinimumHeight(168)
        self.events = events
        self.days = days
        self.end = now
        self.bars = bars

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(QFont("Microsoft YaHei UI", 8))
        w = self.width() - 58
        h = self.height() - 42
        start = self.end - self.days * 86400
        if self.bars:
            last = datetime.fromtimestamp(self.end).date()
            first = datetime.fromtimestamp(start).date()
            counts = [0] * ((last - first).days + 1)
            for t, _, _ in self.events:
                counts[(datetime.fromtimestamp(t).date() - first).days] += 1
            limit = max(2, max(counts))
        else:
            limit = 100
        for i in range(3):
            y = 14 + i * h / 2
            p.setPen(QColor("#e1ebf8"))
            p.drawLine(QPointF(32, y), QPointF(w + 32, y))
            p.setPen(QColor("#7790ad"))
            p.drawText(0, int(y) + 4, str(round(limit * (2 - i) / 2)))
        if self.bars:
            width = w / len(counts)
            for i, n in enumerate(counts):
                x = 32 + (i + 0.5) * width
                height = h * n / limit
                p.setBrush(QColor("#76a7f8"))
                p.setPen(Qt.NoPen)
                bw = min(24, width * 0.65)
                p.drawRoundedRect(QRectF(x - bw / 2, h + 14 - height, bw, height), 3, 3)
                p.setPen(QColor("#617da3"))
                if width >= 32 or i % max(1, int(46 / width) + 1) == 0:
                    p.drawText(
                        QRectF(x - 23, h + 20, 46, 20),
                        Qt.AlignCenter,
                        (first + timedelta(days=i)).strftime("%m/%d"),
                    )
                if n:
                    p.drawText(QRectF(x - 12, h - height - 3, 24, 18), Qt.AlignCenter, str(n))
        else:
            for key, _, color in METRICS:
                prev = None
                p.setPen(QPen(QColor(color), 2))
                for t, _, detail in self.events:
                    point = QPointF(
                        32 + w * (t - start) / (self.end - start),
                        14 + h * (1 - detail["after"][key] / 100),
                    )
                    if prev is not None:
                        p.drawLine(prev, point)
                    p.drawEllipse(point, 2, 2)
                    prev = point
            p.setPen(QColor("#617da3"))
            for i in range(3):
                x = 32 + w * i / 2
                tick = datetime.fromtimestamp(start + (self.end - start) * i / 2)
                p.drawText(
                    QRectF(x - 23, h + 20, 46, 20),
                    Qt.AlignCenter,
                    tick.strftime("%H:%M" if self.days == 1 else "%m/%d"),
                )
        if not self.events:
            p.drawText(self.rect(), Qt.AlignCenter, "本时段暂无互动")
        p.end()


class EmotionPage(QWidget):
    def __init__(self, w):
        super().__init__()
        self.s = w.store
        outer = layout(self)
        page, v = box("body", pad=22, gap=14)
        outer.addWidget(scroll(page))
        top = layout(h=True)
        v.addLayout(top)
        top.addWidget(label("情感中心", "title"))
        self.tag = label("", "mint")
        top.addWidget(self.tag)
        top.addStretch()
        self.period = QComboBox()
        self.period.addItems(["最近 24 小时", "最近 7 天", "最近 30 天"])
        self.period.setCurrentIndex(1)
        self.period.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.period)
        self.note = label()
        v.addWidget(self.note)
        self.metrics = layout(h=True)
        v.addLayout(self.metrics)
        self.charts = layout(h=True)
        v.addLayout(self.charts)
        below = layout(h=True)
        v.addLayout(below, 1)
        card, col = box()
        below.addWidget(card, 2)
        col.addWidget(label("最近情感事件", "sub"))
        self.list = QListWidget()
        self.list.setMinimumHeight(205)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setStyleSheet("QListWidget::item{padding:8px 3px;border-radius:6px;}")
        self.list.currentRowChanged.connect(self.detail)
        col.addWidget(self.list)
        card, col = box()
        below.addWidget(card, 3)
        col.addWidget(label("本地算法演示", "sub"))
        self.details = label("", wrap=True)
        self.details.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.details.setStyleSheet("font-size:14px;")
        self.details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        col.addWidget(self.details)
        col.addStretch()

    def refresh(self):
        now = self.s.now()
        days = (1, 7, 30)[self.period.currentIndex()]
        s = current(self.s, now)
        self.events = self.s.events(now - days * 86400)
        self.tag.setText("模拟 · " + s["name"])
        self.note.setText(
            s["reason"]
            + "    累计互动 "
            + str(s["interaction_count"])
            + " 次"
            + f"    回顾影响 {s['reflection']:+.2f}    关注 {s['attention']:.2f}"
        )
        clear(self.metrics)
        for k, name, color in METRICS:
            card, h = box(h=True, pad=13)
            l = label("●  " + name)
            l.setStyleSheet("color:" + color)
            h.addWidget(l)
            h.addStretch()
            h.addWidget(label(round(s[k]), "title"))
            self.metrics.addWidget(card)
        clear(self.charts)
        for bar, title in enumerate(["情感变化趋势", "每日互动次数"]):
            card, v = box()
            v.addWidget(label(title, "sub"))
            v.addWidget(Chart(self.events, days, now, bar))
            self.charts.addWidget(card, 4 - bar)
        self.list.clear()
        for t, text, d in reversed(self.events):
            self.list.addItem(datetime.fromtimestamp(t).strftime("%m/%d %H:%M") + "   " + text[:20])
        self.list.setCurrentRow(0)
        self.detail(self.list.currentRow())

    def detail(self, i):
        if i < 0:
            self.details.setText("发送一条消息，再选择左侧事件查看计算过程。")
            return
        _, text, d = self.events[-1 - i]
        a = d["analysis"]
        hits = a["hits"]

        def words(k):
            return "、".join(x for hit in hits for x in hit[k])[:38] or "无"

        before, after = d["before"], d["after"]
        changes = "\n".join(
            f"{n} {before[k]:.1f} → {after[k]:.1f} ({d['impact'][k]:+.2f})" for k, n, _ in METRICS
        )
        self.details.setText(
            f"「{text[:65]}」\n关键词　{'、'.join(h['word'] for h in hits)[:40] or '无'}\n否定　{words('neg')}　 程度　{words('mods')}\n表达　{a['feeling']} · {a['intent']} · 强度 {a['power']}\n{changes}\n状态　{before['name']} → {after['name']}\n策略　{after['reason']}"
        )
