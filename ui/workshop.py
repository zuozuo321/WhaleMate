"""音色工作台。未点应用前，预览只使用配置副本。"""
from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QLineEdit, QSlider, QWidget
from services.audition import render
from services.tone import PRESETS
from ui.common import box, button, label, layout, confirm


class Waveform(QWidget):
    """用本轮 WAV 的分段峰值绘制波形，蓝色表示播放进度。"""

    def __init__(self, player):
        super().__init__()
        self.take = None
        self.player = player
        self.setFixedHeight(62)
        player.positionChanged.connect(lambda _: self.update() if self.isVisible() else None)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor("#f0f6ff"))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(self.rect(), 12, 12)
        if self.take is None:
            p.setPen(QColor("#5d779c"))
            p.drawText(self.rect(), Qt.AlignCenter, "生成后在这里查看声波，对比同一句话")
            return
        take = self.take
        playing = self.player.source().toLocalFile().replace("\\", "/") == take.path.as_posix()
        progress = self.player.position() / max(1, self.player.duration()) if playing else 0
        step = max(1, self.width() - 36) / len(take.peaks)
        for i, v in enumerate(take.peaks):
            x, h = 18 + i*step, 1 + 22*v**0.62
            color = "#245ff1" if i / len(take.peaks) < progress else "#87b6ef"
            p.setPen(QPen(QColor(color), min(4, step*.6), Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x, 31-h), QPointF(x, 31+h))


def slider(title, low, high, unit):
    line = layout(h=True, gap=9)
    key = label(title)
    key.setFixedWidth(94)
    line.addWidget(key)
    control = QSlider(Qt.Horizontal)
    control.setRange(low, high)
    control.setAccessibleName(title)
    line.addWidget(control, 1)
    value = label("0" + unit, "number")
    value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    value.setFixedWidth(63)
    line.addWidget(value)
    control.valueChanged.connect(lambda x: value.setText(str(x)+unit))
    return line, control


class Workshop:
    def __init__(self, studio, parent):
        self.studio, self.audio = studio, studio.a
        self.takes = []
        self.blind = False
        self.test_values = []
        card, body = box(pad=20, gap=12)
        parent.addWidget(card)
        top = layout(h=True)
        body.addLayout(top)
        top.addWidget(label("音色与腔调工坊", "title"))
        top.addStretch()
        self.presets = QComboBox()
        self.presets.setMinimumWidth(165)
        self.presets.addItems(["当前声音", *PRESETS, *self.audio.cfg.get("tones", {})])
        top.addWidget(self.presets)
        self.model, v = box("wash", pad=(14, 10, 14, 10), gap=4)
        line, self.lora = slider("LoRA 强度", 0, 120, "%")
        self.lora.setPageStep(5)
        self.lora.setToolTip("只缩放 V5 声学模型的增量。100% 为作者原版，0% 仍使用专属 GPT 和参考录音。")
        line.addWidget(button("恢复 100%", lambda: self.lora.setValue(100), "small"))
        v.addLayout(line)
        v.addWidget(label("原版为 100%  ·  仅改变说话模型，固定使用作者配套参考录音。过高可能失真。", "muted", True))
        body.addWidget(self.model)
        self.match = QCheckBox("偏离参考音色时最多重试两次，可能增加等待时间")
        self.match.setChecked(self.audio.cfg.get("match_voice", True))
        self.match.toggled.connect(lambda on: self.preference("match_voice", on))
        body.addWidget(self.match)
        self.controls = []
        grid = QGridLayout()
        grid.setVerticalSpacing(12)
        grid.setHorizontalSpacing(28)
        body.addLayout(grid)
        for i, args in enumerate([
            ("音高", -4, 4, " 半音"), ("语速", -20, 25, "%"),
            ("明亮度", -6, 6, " dB"), ("温暖度", -6, 6, " dB"),
            ("轻重音反差", -4, 4, " dB"), ("延长停顿", 0, 300, " ms")
        ]):
            line, control = slider(*args)
            grid.addLayout(line, i//2, i%2)
            self.controls.append(control)
        self.expression = QCheckBox("允许情绪改变聊天语速和停顿  ·  立即生效，试听保持中性")
        self.expression.setChecked(bool(self.audio.cfg.get("expressive")))
        self.expression.toggled.connect(lambda on: self.preference("expressive", on))
        body.addWidget(self.expression)
        self.presets.currentTextChanged.connect(self.load)
        self.load("当前声音")
        self.text = QLineEdit("今天的声音，比昨天自然一点了吗？")
        self.text.setMaxLength(120)
        self.text.setPlaceholderText("输入用于试听的句子")
        body.addWidget(self.text)
        self.wave = Waveform(self.audio.player)
        body.addWidget(self.wave)
        row = layout(h=True, gap=6)
        body.addLayout(row)
        self.preview_button = button("生成试听", self.preview, "primary", "play")
        self.compare = button("三档盲听", lambda: self.preview(True), "soft", "wave")
        self.compare.setToolTip("三次真实合成，只更改专属权重，隐藏顺序。任意选择后查看参数。")
        row.addWidget(self.preview_button)
        row.addWidget(self.compare)
        row.addWidget(button("停止", self.stop, "soft", "stop"))
        row.addStretch()
        self.actions = [button(t, lambda i=i: self.play(i), "soft") for i, t in enumerate(("再听一次", "对比原声", "C"))]
        self.original = self.actions[1]
        for b in self.actions:
            row.addWidget(b)
        self.choose = button("选这档", self.select_take, "primary")
        row.addWidget(self.choose)
        self.note = label("", "muted", True)
        body.addWidget(self.note)
        self.name = QLineEdit()
        self.name.setPlaceholderText("给这组参数取个名字")
        self.name.setMaxLength(24)
        line = layout(h=True, gap=6)
        body.addLayout(line)
        line.addWidget(self.name, 1)
        line.addWidget(button("存为预设", self.store, "soft"))
        line.addWidget(button("删除预设", self.remove, "small"))
        line.addWidget(button("应用到聊天", self.apply, "primary"))
        self.engine_changed()

    def preference(self, key, enabled):
        self.audio.cfg[key] = enabled
        self.audio.save()

    def engine_changed(self):
        self.clear_samples()
        v5 = self.audio.cfg.get("gsv", False)
        self.model.setVisible(v5)
        self.compare.setVisible(v5)
        self.match.setVisible(not v5 and not self.audio.cfg.get("fast_voice"))
        self.note.setText("试听不会更改聊天音色。选定后点应用，手机和电脑的新回复都会使用。")

    def values(self):
        return [s.value() for s in self.controls]

    def load(self, name):
        cfg = self.audio.cfg
        values = (PRESETS | cfg.get("tones", {})).get(name, cfg.get("tone", [0]*6))
        for control, value in zip(self.controls, values):
            control.setValue(value)
        weight = cfg.get("lora", 100) if name == "当前声音" else cfg.get("tone_weights", {}).get(name, 100)
        self.lora.setValue(weight)

    def store(self):
        name = self.name.text().strip()
        tones = self.audio.cfg.setdefault("tones", {})
        if not name or name in PRESETS or name == "当前声音":
            self.note.setText("请给预设取一个新的名字")
            return
        if name in tones and not confirm(self.studio.w, "覆盖同名预设？"):
            return
        tones[name] = self.values()
        self.audio.cfg.setdefault("tone_weights", {})[name] = self.lora.value()
        self.audio.save()
        if self.presets.findText(name) < 0:
            self.presets.addItem(name)
        self.presets.setCurrentText(name)
        self.note.setText("已保存六项调音与 V5 强度。应用后用于聊天。")

    def remove(self):
        name = self.presets.currentText()
        tones = self.audio.cfg.get("tones", {})
        if name not in tones:
            self.note.setText("只能删除自定义预设")
        elif confirm(self.studio.w, "删除所选预设？已应用的声音保持不变。"):
            del tones[name]
            self.audio.cfg.get("tone_weights", {}).pop(name, None)
            self.audio.save()
            self.presets.removeItem(self.presets.currentIndex())

    def apply(self):
        self.audio.cfg["tone"] = self.values()
        if self.audio.cfg.get("gsv"):
            self.audio.cfg["lora"] = self.lora.value()
        self.audio.save()
        self.note.setText("已应用到新合成的聊天语音，历史音频和唱歌保持原样")

    def stop(self):
        # 这个按钮只管理工坊，不应打断正在进行的点歌、朗读或录音。
        if self.audio.channel == "audition":
            self.audio.stop()
        elif "lab" in self.audio.jobs:
            self.audio.cancel("lab")
            self.audio.note("已停止试听")
        else:
            self.note.setText("当前没有正在进行的试听")
            return
        self.note.setText("已停止试听")

    def clear_samples(self):
        self.audio.cancel("lab")
        if self.audio.channel == "audition":
            self.audio.stop()
        self.audio.audition_dir = None
        self.takes = []
        self.blind = False
        self.wave.take = None
        self.wave.update()
        self.choose.hide()
        for b in self.actions:
            b.hide()
            b.setEnabled(False)

    def preview(self, blind=False):
        text, values, scale = self.text.text().strip(), self.values(), self.lora.value()
        if not text:
            self.note.setText("请填入试听文字")
            return
        if self.audio.channel == "audition":
            self.stop()
        if self.audio.busy() or self.audio.reading:
            self.note.setText("请先停止播放或等待当前任务完成")
            return
        self.clear_samples()
        self.blind, self.test_values = blind, values
        self.note.setText("正在准备本地声音，首次加载需要一些时间…")
        self.audio.start("lab", lambda e: render(e, text, values, scale, blind), self.ready)

    def ready(self, takes):
        self.takes = takes
        self.audio.audition_dir = takes[0].path.parent
        self.choose.setVisible(self.blind)
        names = "ABC" if self.blind else ("再听一次", "对比原声")
        for action, name in zip(self.actions, names):
            action.setText(name)
            action.setEnabled(True)
            action.show()
        self.play(0)

    def play(self, index):
        if not self.takes or self.audio.reading or self.audio.mic:
            self.note.setText("请先结束录音或朗读")
            return
        take = self.takes[index]
        if not take.path.is_file():
            self.clear_samples()
            self.note.setText("试听已清理，请重新生成")
            return
        self.current = index
        self.wave.take = take
        self.wave.update()
        self.audio.play(take.path, "audition")
        title = "试听 " + "ABC"[index] if self.blind else ("调音版", "原声")[index]
        prompt = "切换 A、B、C，点选这档揭晓强度" if self.blind else "两版使用同一次合成"
        self.note.setText(f"{title}    {take.seconds:.1f} 秒    /    {prompt}")

    def select_take(self):
        if not self.takes or not self.blind:
            return
        for control, value in zip(self.controls, self.test_values):
            control.setValue(value)
        self.lora.setValue(self.takes[self.current].scale)
        results = "     ".join(f"{name}  {take.scale}%" for name,take in zip("ABC",self.takes))
        self.note.setText(f"{results}     已选 {'ABC'[self.current]}，点应用后用于聊天")
