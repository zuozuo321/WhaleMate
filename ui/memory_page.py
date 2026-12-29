from collections import Counter
from datetime import datetime

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHeaderView,
    QLineEdit,
    QListWidget,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from core import memory
from ui.common import box, button, confirm, info, label, layout


class MemoryPage(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w, self.s = w, w.store
        v = layout(self, pad=24, gap=14)
        top = layout(h=True)
        v.addLayout(top)
        top.addWidget(label("记忆中心", "title"))
        self.total = label("", "tag")
        top.addWidget(self.total)
        top.addStretch()
        self.auto = QCheckBox("启用长期记忆")
        self.auto.clicked.connect(self.toggle)
        top.addWidget(self.auto)
        top.addWidget(button("导入微信", self.import_chat, "soft"))
        top.addWidget(button("新增记忆", self.add, "primary", "add"))
        filters = layout(h=True)
        v.addLayout(filters)
        self.category = QComboBox()
        self.category.currentIndexChanged.connect(self.filter)
        filters.addWidget(self.category)
        self.search = QLineEdit()
        self.search.setPlaceholderText("按内容搜索")
        self.search.textChanged.connect(self.filter)
        filters.addWidget(self.search, 1)
        self.history = QCheckBox("含已替代")
        self.history.toggled.connect(self.filter)
        filters.addWidget(self.history)
        self.table = t = QTableWidget(0, 5)
        t.setHorizontalHeaderLabels(["类别", "记忆内容", "重要", "状态", "更新日期"])
        t.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for col, width in [(0, 92), (2, 58), (3, 72), (4, 110)]:
            t.setColumnWidth(col, width)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.verticalHeader().hide()
        t.setShowGrid(False)
        t.verticalHeader().setDefaultSectionSize(41)
        t.cellDoubleClicked.connect(lambda *_: self.edit())
        t.itemSelectionChanged.connect(self.source)
        v.addWidget(t, 3)
        actions = layout(h=True, gap=3)
        v.addLayout(actions)
        self.meta = button("查看来源", self.show_source, "small")
        actions.addWidget(self.meta)
        actions.addStretch()
        actions.addWidget(button("确认有效", self.activate, "soft"))
        actions.addWidget(button("编辑", self.edit))
        actions.addWidget(button("删除", self.remove))
        actions.addWidget(button("清空全部", self.w.clear_memories, "danger"))
        card, b = box(pad=14)
        v.addWidget(card, 2)
        row = layout(h=True)
        b.addLayout(row)
        row.addWidget(label("检索演示", "sub"))
        self.query = QLineEdit()
        self.query.setPlaceholderText("例如， 我喜欢什么？")
        self.query.returnPressed.connect(self.retrieve)
        row.addWidget(self.query, 1)
        row.addWidget(button("计算排名", self.retrieve, "soft"))
        self.results = QListWidget()
        self.results.setMinimumHeight(68)
        b.addWidget(self.results)
        self.rows = []

    def import_chat(self):
        from ui.import_dialog import ImportDialog
        if self.w.demo:
            info(self, "请切换到日常空间导入，避免课堂演示展示真实记录。")
            return
        if self.w.job:
            info(self, "请等待当前回复完成。")
            return
        self.w.roam.cancel()
        ImportDialog(self).exec()

    def toggle(self):
        self.w.cancel()
        self.s.save({"memory": self.auto.isChecked()})
        self.w.settings.fields["memory"].setChecked(self.auto.isChecked())
        self.w.update_panel()
        self.refresh()

    def refresh(self):
        self.rows = self.s.rows("""SELECT m.* FROM memories m LEFT JOIN points p ON p.fact=m.id WHERE p.id IS NULL OR (p.enabled=1 AND p.layer!='归档' AND p.trust!='待确认') ORDER BY m.updated_at DESC,m.id DESC""")
        self.auto.setChecked(self.s.cfg["memory"])
        counts = Counter(r["category"] for r in self.rows if r["status"] == "有效")
        self.total.setText(f"{sum(counts.values())} 有效  /  {len(self.rows)} 条")
        idx = self.category.currentIndex()
        self.category.blockSignals(True)
        self.category.clear()
        self.category.addItems(["全部分类"] + [f"{k}  ·  {counts[k]}" for k in memory.CATEGORIES])
        self.category.setCurrentIndex(max(0, idx))
        self.category.blockSignals(False)
        self.filter()
        self.retrieve()

    def filter(self):
        i = self.category.currentIndex()
        self.visible = [
            r
            for r in self.rows
            if (i <= 0 or r["category"] == memory.CATEGORIES[i - 1])
            and self.search.text().casefold() in r["content"].casefold()
            and (self.history.isChecked() or r["status"] == "有效")
        ]
        t = self.table
        t.clearSelection()
        t.setRowCount(len(self.visible))
        for j, r in enumerate(self.visible):
            for col, val in enumerate(
                [
                    r["category"],
                    r["content"],
                    r["importance"],
                    r["status"],
                    datetime.fromtimestamp(r["updated_at"]).strftime("%Y-%m-%d"),
                ]
            ):
                cell = QTableWidgetItem(str(val))
                cell.setToolTip(str(val))
                t.setItem(j, col, cell)
        if self.visible:
            t.selectRow(0)
        self.source()

    def selected(self):
        i = self.table.currentRow()
        if self.table.selectedItems() and 0 <= i < len(self.visible):
            return self.visible[i]

    def source(self):
        r = self.selected()
        self.meta.setEnabled(bool(r))
        self.meta.setText("来源 · " + r["origin"] + "   ›" if r else "未选中记忆")

    def show_source(self):
        r = self.selected()
        if r:
            source = self.s.message(r["source_message_id"])
            desc = (
                source
                if source
                else ("原会话已删除" if r["origin"] == "用户消息" else "手动添加或编辑")
            )
            info(
                self,
                desc[:500]
                + "\n\n访问次数 "
                + str(r["access_count"])
                + "   更新于 "
                + datetime.fromtimestamp(r["updated_at"]).strftime("%Y-%m-%d %H:%M"),
            )

    def changed(self):
        self.w.refresh()
        self.refresh()

    def activate(self):
        r = self.selected()
        if r and confirm(self, "确认这条事实为当前有效记忆？同一属性的旧值将标为已替代。"):
            self.w.cancel()
            with self.s.db:
                memory.confirm_fact(self.s, r, self.s.now())
            self.changed()

    def remove(self):
        r = self.selected()
        if r and confirm(self, "删除这条记忆并停止引用此前的上下文？聊天历史仍可见。"):
            self.w.cancel()
            with self.s.db:
                memory.forget(self.s, r["id"])
            self.changed()

    def edit(self):
        if self.selected():
            self.add(self.selected())

    def add(self, r=None):
        dialog = QDialog(self)
        dialog.setWindowTitle("编辑记忆" if r else "新增记忆")
        form = QFormLayout(dialog)
        cat = QComboBox()
        cat.addItems(memory.CATEGORIES)
        content = QLineEdit()
        content.setMinimumWidth(310)
        content.setPlaceholderText("例如，我喜欢牛奶")
        imp = QSpinBox()
        imp.setRange(1, 5)
        imp.setValue(3)
        if r:
            cat.setCurrentText(r["category"])
            content.setText(r["content"])
            imp.setValue(r["importance"])
        form.addRow("类别", cat)
        form.addRow("内容", content)
        form.addRow("重要程度", imp)
        form.addRow(label("同一属性的新值将替代旧值。", "muted"))
        ok = button("保存", dialog.accept, "primary")
        form.addRow(ok)
        if dialog.exec():
            self.w.cancel()
            try:
                memory.manual(
                    self.s,
                    cat.currentText(),
                    content.text().strip(),
                    imp.value(),
                    self.s.now(),
                    r and r["id"],
                )
                self.changed()
            except ValueError as exc:
                info(self, str(exc))

    def retrieve(self):
        self.results.clear()
        q = self.query.text().strip()
        rows = memory.rank(self.s.live_facts(), q, self.s.now(), self.s.cfg["top_k"])
        for i, r in enumerate(rows, 1):
            self.results.addItem(
                f"{i}    {r['content'][:12]}    相关 {r['R']:.2f}   重要 {r['I']:.2f}   新鲜 {r['T']:.2f}   综合 {r['score']:.3f}"
            )
        if not rows:
            self.results.addItem(
                "没有相关有效记忆"
                if q
                else "综合分 = 0.5 × 文本相关性 + 0.3 × 重要程度 + 0.2 × 时间新鲜度"
            )
