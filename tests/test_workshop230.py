"""声音工坊与会话搜索的本地回归。只用临时库和自建 PCM，不做模型质量判断。
真实 V5 的权重切换和恢复另见 scripts/check_adapter.py。
"""
import json
from contextlib import nullcontext
from types import SimpleNamespace
import wave

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication

from scripts.wm_lora import VoiceAdapter
from services.audition import inspect_take, render
from ui.main_window import Window


def tone(path, count=101):
    """留一个位于最末帧的脉冲，能发现波形提前终止或多出空白的问题。"""
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(bytes(2 * (count - 1)) + b"\x00\x40")
    return path


def test_search_history_literal_substring(s):
    s.rename(1, "搜索_100%")
    other = s.create("备用会话")
    with s.db:
        s.add(other, "user", "还要研究 Python", "输入", s.now())
        s.add(other, "assistant", "PYTHON 应用", "回复", s.now() + 1)
    assert [r["id"] for r in s.chats("pYtHon")] == [other]
    assert [r["id"] for r in s.chats("研究")] == [other]
    for query in ("%", "_"):
        assert [r["id"] for r in s.chats(query)] == [1]
    assert not s.chats("' OR 1=1 --")
    assert len(s.chats()) == 2
    s.delete(other)
    assert not s.chats("python")


def test_waveform_preserves_last_sample(tmp_path):
    path = tone(tmp_path / "signal.wav")
    take = inspect_take(path, 100)
    assert take.seconds == pytest.approx(101 / 16000)
    assert take.peaks == (0,) * 99 + (1.0,)
    assert inspect_take(path, 100, 200).peaks[-1] == 1
    with pytest.raises(ValueError):
        inspect_take(path, 100, 0)
    path.write_bytes(path.read_bytes()[:-10])
    with pytest.raises(ValueError, match="不完整"):
        inspect_take(path, 100)


def test_empty_and_silent_are_different(tmp_path):
    path = tmp_path / "empty.wav"
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(b"")
    with pytest.raises(ValueError, match="没有有效采样"):
        inspect_take(path, 100)
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(bytes(200))
    assert inspect_take(path, 100).peaks == (0,) * 100


def test_cancelling_blind_audition_restores_config():
    def cancel():
        raise InterruptedError

    cfg = {"tone": [1] * 6, "lora": 48, "gsv": True}
    engine = SimpleNamespace(cfg=cfg, check=cancel)
    with pytest.raises(InterruptedError):
        render(engine, "语音测试", [0] * 6, 70, True)
    assert engine.cfg is cfg
    assert cfg == {"tone": [1] * 6, "lora": 48, "gsv": True}
    with pytest.raises(ValueError, match="V5"):
        render(SimpleNamespace(cfg={}), "语音测试", [0] * 6, 100, True)


@pytest.mark.parametrize("scale", [-1, 121, 65.0, True, "70"])
def test_strength_is_bounded_integer(scale):
    with pytest.raises(ValueError):
        VoiceAdapter(None).select(scale)


def test_adapter_without_layers_and_observer_cleanup():
    adapter = VoiceAdapter(None)
    adapter.select(100)  # 没调音时不需要访问模型
    with pytest.raises(RuntimeError, match="LoRA"):
        adapter.select(70)
    module = SimpleNamespace(get_peft_model=object())
    original = module.get_peft_model
    with pytest.raises(LookupError):
        with adapter.observe(module):
            assert module.get_peft_model is not original
            raise LookupError
    assert module.get_peft_model is original


def test_strength_failure_never_claims_old_value():
    # 只测试中断恢复分支，不触发任何模型推理。
    adapter = VoiceAdapter(SimpleNamespace(no_grad=nullcontext))
    adapter.percent = 70
    values = []

    def fail(value):
        raise RuntimeError("写入中断")

    target = SimpleNamespace(weight=SimpleNamespace(copy_=fail))
    adapter.layers = [(target, None, None, 1.0)]
    adapter.original = [object()]
    with pytest.raises(RuntimeError):
        adapter.select(100)
    assert adapter.percent is None
    target.weight.copy_ = values.append
    adapter.select(100)
    assert values == adapter.original and adapter.percent == 100


@pytest.fixture
def desk(s):
    app = QApplication.instance() or QApplication([])
    w = Window(s, "dev")
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.audio.output.setMuted(True)
    try:
        yield w
    finally:
        app.processEvents()
        w.close()
        w.deleteLater()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()


def test_search_does_not_show_message_previews(desk):
    w = desk
    cid = w.store.create("草稿")
    with w.store.db:
        w.store.add(cid, "user", "只搜索这条文字", "输入", w.store.now())
    w.lookup.setText("  搜索这条  ")
    w.refresh_list()
    assert w.list.count() == 1
    assert w.list.item(0).toolTip() == w.list.item(0).text() == "草稿"
    w.open_first()
    assert w.cid == cid and not w.lookup.text() and w.list.count() == 2


def test_blind_selection_is_not_applied_until_save(desk, tmp_path, monkeypatch):
    w = desk
    audio = w.audio
    lab = w.studio.workshop
    w.studio.engine.setCurrentIndex(2)
    assert not lab.model.isHidden() and not lab.compare.isHidden()
    played = []
    monkeypatch.setattr(audio, "play", lambda path, channel: played.append((path, channel)))
    takes = [inspect_take(tone(tmp_path / f"{i}.wav"), n) for i, n in enumerate((115, 70, 100))]
    lab.blind = True
    lab.test_values = [1, -3, 2, 0, 2, 100]
    lab.ready(takes)
    assert "115%" not in lab.note.text()
    lab.actions[1].click()
    assert played == [(take.path, "audition") for take in takes[:2]]
    assert "70%" not in lab.note.text()
    lab.select_take()
    assert lab.lora.value() == 70
    assert lab.values() == lab.test_values
    assert audio.cfg["lora"] == 100
    lab.name.setText("课堂音色")
    lab.store()
    assert audio.cfg["lora"] == 100
    lab.presets.setCurrentText("当前声音")
    assert lab.lora.value() == 100
    lab.presets.setCurrentText("课堂音色")
    assert lab.lora.value() == 70
    lab.apply()
    cfg = json.loads(w.store.rows("SELECT body FROM audio_settings")[0]["body"])
    assert cfg["tone_weights"]["课堂音色"] == cfg["lora"] == 70
    assert cfg["tone"] == lab.test_values
    w.studio.engine.setCurrentIndex(1)
    assert not lab.takes and lab.wave.take is None and audio.audition_dir is None
    assert lab.model.isHidden() and lab.compare.isHidden() and lab.choose.isHidden()
    assert all(b.isHidden() for b in lab.actions)


def test_stop_only_cancels_workshop(desk, monkeypatch):
    w = desk
    stopped = []
    monkeypatch.setattr(w.audio, "stop", lambda: stopped.append(w.audio.channel))
    w.audio.channel = "song"
    w.studio.workshop.stop()
    assert not stopped
    w.audio.channel = "audition"
    w.studio.workshop.stop()
    assert stopped == ["audition"]
    w.audio.channel = ""
