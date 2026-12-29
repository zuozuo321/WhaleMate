from PySide6.QtCore import Qt
from PySide6.QtWidgets import QProgressBar

from ui.common import box, button, clear, label, layout, vector

METRICS = (
    ("mood_value", "心情值", "#5385f3"),
    ("energy", "活力值", "#39bc9e"),
    ("curiosity", "好奇心", "#f4af55"),
    ("familiarity", "熟悉度", "#9782ee"),
)


def panel(chat, state, memories):
    l = chat.panel
    clear(l)
    w, v = box(pad=0, gap=0)
    l.addWidget(w)
    v.addWidget(vector("sea.svg", 272, 163), 0, Qt.AlignCenter)
    inner = layout(pad=(18, 14, 18, 20), gap=10)
    v.addLayout(inner)
    row = layout(h=True)
    row.addWidget(label(chat.cfg["name"], "sub"))
    row.addStretch()
    row.addWidget(label(state["name"], "mint"))
    inner.addLayout(row)
    inner.addWidget(label(state["reason"], "muted", True))
    for key, title, color in METRICS:
        row = layout(h=True)
        row.addWidget(label(title))
        row.addStretch()
        row.addWidget(label(round(state[key])))
        inner.addLayout(row)
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setTextVisible(False)
        bar.setValue(round(state[key]))
        bar.setFixedHeight(7)
        bar.setStyleSheet(
            f"QProgressBar{{background:#eff3fa;border:none;border-radius:3px;}}QProgressBar::chunk{{background:{color};border-radius:3px;}}"
        )
        inner.addWidget(bar)
    inner.addWidget(button("查看情感详情   ›", lambda: chat.win.go(2), "soft"))
    card, v = box(gap=12)
    l.addWidget(card)
    row = layout(h=True)
    row.addWidget(label("最近记忆", "sub"))
    row.addStretch()
    row.addWidget(button("全部  ›", lambda: chat.win.go(1), "small"))
    v.addLayout(row)
    for r in memories[:3]:
        t = r["content"]
        v.addWidget(label("•   " + t[:28] + ("…" if len(t) > 28 else ""), wrap=True))
    if not memories:
        v.addWidget(label("还没有记忆" if chat.cfg["memory"] else "记忆已关闭", "muted"))
    l.addStretch()
