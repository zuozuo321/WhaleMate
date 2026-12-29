"""课堂空间的功能导览。各入口只打开对应页面，不生成会话、草稿或回复。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from ui.common import box, button, icon, label, layout, scroll

# 页码对应 Window.tabs 的内部顺序，展示顺序与侧栏保持一致。
FEATURES = (
    (0, "chat", "聊天", "搜索历史会话，查看本轮回复用到了哪些记忆。"),
    (1, "book", "记忆中心", "查看记忆强度、关联和来源，置顶或恢复记忆。"),
    (2, "heart", "情感中心", "查看状态趋势，选择一条消息了解本地情绪分析结果。"),
    (4, "music", "音乐与翻唱", "管理本地曲库，选择片段、调整音高与伴奏音量。"),
    (5, "wave", "声音工坊", "调节音高、语速和停顿。配置 V5 后可盲听三档音色。"),
    (3, "settings", "角色设置", "编辑角色名称、表达风格、头像与表情使用频率。"),
)


class Tour(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.host = window
        self.setWindowTitle("WhaleMate · 功能导览")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(min(630, window.width() - 32), min(604, window.height() - 48))
        compact = self.height() < 595
        body = layout(self, pad=12 if compact else 18, gap=6 if compact else 10)
        body.addWidget(label("功能导览", "title"))
        body.addWidget(
            label(
                "课堂空间使用虚构数据，聊天固定离线。合成语音和翻唱需配置本地引擎。", "muted", True
            )
        )
        page, rows = box("body", pad=8 if compact else 10, gap=5 if compact else 8)
        body.addWidget(scroll(page), 1)
        for index, symbol, title, description in FEATURES:
            row, content = box(h=True, pad=8 if compact else 12)
            rows.addWidget(row)
            mark = label()
            mark.setPixmap(icon(symbol, "#376de4").pixmap(24, 24))
            content.addWidget(mark)
            copy = layout(gap=4)
            copy.addWidget(label(title, "sub"))
            copy.addWidget(label(description, "muted", True))
            content.addLayout(copy, 1)
            link = button("打开", lambda index=index: self.navigate(index), "soft")
            link.setAccessibleName("打开" + title)
            content.addWidget(link)
        rows.addStretch()
        body.addWidget(button("关闭", self.reject, "primary"), 0, Qt.AlignRight)

    def navigate(self, index: int) -> None:
        self.host.go(index)
        if index == 3:
            tabs = self.host.settings.tabs
            for i in range(tabs.count()):
                if tabs.tabText(i) == "角色":
                    tabs.setCurrentIndex(i)
                    break
        self.accept()
