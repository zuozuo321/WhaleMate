from app.version import VERSION
from pathlib import Path

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QLineEdit,
    QPlainTextEdit,
    QSpinBox,
    QTabWidget,
    QWidget,
)

from app.paths import config
from core import memory
from services import credentials
from services.worker import Worker
from ui.common import box, button, confirm, info, label, layout, scroll, vector


class Settings(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w, self.s = w, w.store
        self.fields = {}
        self.test_worker = Worker()
        self.test_worker.finished.connect(self.result)
        self.running = None
        v = layout(self, pad=22, gap=12)
        head = layout(h=True)
        v.addLayout(head)
        head.addWidget(label("设置", "title"))
        head.addStretch()
        head.addWidget(button("恢复默认", self.reset))
        head.addWidget(button("保存设置", self.save, "primary"))
        self.tabs = QTabWidget()
        v.addWidget(self.tabs)
        self.model()
        self.character()
        self.page("聊天")
        self.field("font", "消息字号（像素）", 12, 24)
        self.field("stream", "流式显示")
        self.field("context", "历史消息上限（条）", 1, 80)
        self.field("shortcut", "发送快捷键", ["Enter", "Ctrl + Enter"])
        self.page("记忆")
        self.field("auto_review", "空闲三分钟后本地整理经历")
        self.field("review_minutes", "自动漫游间隔（分钟）", 30, 1440)
        self.field("half_days", "时间半衰期（天）", 1, 3650)
        self.field("half_turns", "互动半衰期（轮）", 1, 50000)
        self.field("resident_budget", "常驻摘要字符数", 100, 2000)
        self.field("active_budget", "相关经历字符数", 100, 3000)
        self.field("archive_budget", "查档字符数", 100, 1500)
        self.field("memory", "启用自动提取和检索")
        self.field("top_k", "命中条数上限", 1, 10)
        self.field("retention", "记忆保留策略", ["永久保留", "近期事件保留 30 天"])
        self.form.addRow(label("关闭后停止提取和检索。记忆中心仍可管理已存条目。", "muted", True))
        self.data()
        self.page("关于")
        self.form.addRow(vector("whale.svg", 152, 114))
        self.form.addRow(label(f"大肥鱼情感伙伴   WhaleMate    V{VERSION}", "title"))
        self.form.addRow(
            label(
                "一款独立的 Windows AI 聊天工具。情绪为本地模拟数值。离线模式使用规则模板，课堂演示采用独立虚构数据。",
                wrap=True,
            )
        )
        self.form.addRow(
            label(
                "Python 3.11   /   PySide6   /   SQLite   /   OpenAI SDK   /   Pillow",
                "muted",
                True,
            )
        )
        self.form.addRow(
            label(
                "蓝鲸图案与表情由本项目绘制。组件许可及来源见随附的第三方资源说明与 licenses 目录。",
                wrap=True,
            )
        )
        self.load(self.s.cfg)

    def page(self, name):
        card, v = box("left", pad=24, gap=18)
        self.form = QFormLayout()
        self.form.setSpacing(15)
        self.form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        v.addLayout(self.form)
        v.addStretch()
        self.tabs.addTab(scroll(card), name)

    def field(self, key, title, lo=None, hi=None, multi=False):
        value = self.s.cfg[key]
        if isinstance(lo, list):
            item = QComboBox()
            item.addItems(lo)
        elif isinstance(value, bool):
            item = QCheckBox()
        elif isinstance(value, (float, int)):
            item = QDoubleSpinBox() if isinstance(value, float) else QSpinBox()
            item.setRange(lo, hi)
            if isinstance(value, float):
                item.setSingleStep(0.1)
        elif multi:
            item = QPlainTextEdit()
            item.setFixedHeight(88)
        else:
            item = QLineEdit()
            item.setMaxLength(24 if key == "name" else 400)
        self.form.addRow(title, item)
        self.fields[key] = item
        return item

    def model(self):
        self.page("模型")
        self.field("online", "使用在线模型").setDisabled(self.w.demo)
        self.field("url", "API Base URL")
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("留空沿用该地址的 Windows 凭据")
        self.key.setDisabled(self.w.demo)
        self.form.addRow("API Key", self.key)
        self.field("model", "模型名称")
        self.field("temperature", "Temperature", 0.0, 2.0)
        self.field("tokens", "最大输出长度（token）", 16, 16384)
        self.field("timeout", "超时（秒）", 3, 180)
        self.test = button("测试连接", self.probe, "soft")
        self.test.setDisabled(self.w.demo)
        self.erase = button("移除该地址的凭据", self.erase_key, "danger")
        self.erase.setDisabled(self.w.demo)
        self.form.addRow(self.test, self.erase)
        self.form.addRow(
            label(
                "课堂演示固定离线。"
                if self.w.demo
                else "在线请求会向所填服务发送当前输入、角色设定、近期对话和命中的记忆。测试连接仅发送一句测试文本，可能计费。",
                "muted",
                True,
            )
        )

    def character(self):
        self.page("角色")
        self.field("name", "角色名称")
        self.field("bio", "角色简介")
        self.field("persona", "人格与情绪表达", multi=True)
        self.field("style", "回复风格与长度", multi=True)
        self.field("example", "示例对话", multi=True)
        self.field("avatar", "头像路径").setReadOnly(True)
        self.form.addRow(
            button("选择头像", self.choose),
            button("恢复默认人格", lambda: self.load(config("persona")), "soft"),
        )
        self.field("stickers", "启用表情")
        self.field("frequency", "表情概率（%）", 0, 100)
        self.form.addRow(
            label("个性文本用于在线提示。离线聊天使用角色名称与内置示例模板。", "muted", True)
        )

    def data(self):
        self.page("数据")
        self.form.addRow(
            label(
                "当前空间　" + {"demo": "课堂演示", "dev": "开发", "personal": "日常"}[self.w.mode],
                "sub",
            )
        )
        self.form.addRow(label(str(self.s.path.parent), "muted", True))
        self.form.addRow(
            label("导出和备份含可读的消息及记忆，请妥善保管。不会导出 Windows 凭据。", wrap=True)
        )
        self.form.addRow(
            button("导出 JSON", lambda: self.export(False), "soft"),
            button("备份数据库", lambda: self.export(True), "soft"),
        )
        self.form.addRow(
            button("清空聊天记录", self.clear_chats, "danger"),
            button("清空全部记忆", self.w.clear_memories, "danger"),
        )
        if self.w.demo:
            self.form.addRow(button("重置课堂演示", self.reseed, "primary"))

    def load(self, cfg):
        for k, value in cfg.items():
            item = self.fields[k]
            if isinstance(item, QCheckBox):
                item.setChecked(value)
            elif isinstance(item, QPlainTextEdit):
                item.setPlainText(value)
            elif isinstance(item, QLineEdit):
                item.setText(value)
            elif isinstance(item, QComboBox):
                item.setCurrentText(value)
            else:
                item.setValue(value)
        self.key.clear()

    def values(self):
        cfg = {}
        for k, item in self.fields.items():
            if isinstance(item, QCheckBox):
                value = item.isChecked()
            elif isinstance(item, QLineEdit):
                value = item.text().strip()
            elif isinstance(item, QPlainTextEdit):
                value = item.toPlainText().strip()[:2400]
            elif isinstance(item, QComboBox):
                value = item.currentText()
            else:
                value = item.value()
            cfg[k] = value
        if not credentials.valid(cfg["url"]) or not cfg["model"] or not cfg["name"]:
            info(self, "请检查名称与 API 地址。支持 HTTPS 或本机 HTTP，不要在地址里填写密钥。")
            return
        return cfg

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择头像", "", "图片 (*.png *.jpg *.jpeg)")
        if path and not QPixmap(path).isNull():
            self.fields["avatar"].setText(path)

    def erase_key(self):
        cfg = self.values()
        if cfg and confirm(self, "从 Windows 凭据管理器中移除此地址的密钥？"):
            try:
                credentials.write(self.w.mode, cfg["url"], "")
                self.key.clear()
                info(self, "该地址的凭据已移除。")
            except Exception:
                info(self, "无法访问 Windows 凭据管理器。")

    def save(self):
        cfg = self.values()
        if not cfg:
            return
        if (
            cfg["retention"] != self.s.cfg["retention"]
            and "30" in cfg["retention"]
            and not confirm(self, "将删除超过 30 天的近期事件。继续吗？")
        ):
            return
        if (
            cfg["auto_review"]
            and not self.s.cfg["auto_review"]
            and not confirm(
                self,
                "空闲三分钟后，在本机整理活跃经历，生成带来源的概括和待核实假设。每天最多自动三次，不调用在线服务。启用吗？",
            )
        ):
            return
        if self.key.text().strip() and not self.w.demo:
            try:
                credentials.write(self.w.mode, cfg["url"], self.key.text().strip())
            except Exception:
                info(self, "无法写入 Windows 凭据管理器，设置未保存。")
                return
        self.w.cancel()
        self.s.save(cfg)
        with self.s.db:
            memory.expire(self.s, self.s.now())
        self.key.clear()
        self.w.rebuild()
        info(self, "设置已保存。")

    def reset(self):
        if confirm(self, "恢复默认设置和人格？聊天记录、记忆与已保存的 Windows 凭据保留。"):
            self.load(config("default") | config("persona"))
            self.save()

    def probe(self):
        cfg = self.values()
        self.w.roam.cancel()
        if cfg and not self.running:
            self.test.setEnabled(False)
            self.test.setText("连接中…")
            cfg.update(online=True, tokens=32)
            job = dict(cfg=cfg, messages=[dict(role="user", content="请回复 OK")])
            self.running = self.test_worker.start(0, job, self.w.mode, self.key.text().strip())

    @Slot(int, str, str)
    def result(self, n, text, error):
        self.running = None
        self.test.setEnabled(True)
        self.test.setText("测试连接")
        info(self, error or "连接成功，已收到文本。")

    def export(self, backup):
        suffix = "sqlite" if backup else "json"
        file, _ = QFileDialog.getSaveFileName(self, "保存到", "WhaleMate." + suffix, "*." + suffix)
        if not file:
            return
        if Path(file).resolve() == self.s.path.resolve():
            info(self, "请另选文件，不能覆盖当前数据库。")
            return
        try:
            if backup:
                self.s.backup(file)
            else:
                self.s.export(file)
            info(self, "已保存到 " + file)
        except Exception:
            info(self, "保存失败，请检查文件位置和权限。")

    def clear_chats(self):
        if confirm(
            self, "清空当前空间的全部聊天、表情记录和情感历史？关联经历撤回，提取的事实待确认。"
        ):
            self.w.cancel()
            self.s.delete()
            self.w.select(self.s.chats()[0]["id"])

    def reseed(self):
        if confirm(self, "重置课堂空间的聊天、记忆、情绪和设置为虚构样本？"):
            from app.demo import seed

            self.w.cancel()
            seed(self.s, True)
            self.load(self.s.cfg)
            self.w.cid = self.s.chats()[0]["id"]
            self.w.rebuild()
            self.w.go(0)
