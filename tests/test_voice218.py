from types import SimpleNamespace
import pytest
from core.sound import sentences
from ui.audio import Audio
from services.audio import Engine, defaults


@pytest.mark.parametrize("text", [
    "这是第一句很长的开头。最后。",
    "连续说话没有句号" * 50 + "完",
    "第一段说到这里，" * 50 + "第二段也说完了。",
    "English and 中文混排！还有最后一句",
])
def test_stream_tail(text):
    tail = ""
    all_parts = []
    for c in text:
        chunks, tail = sentences(tail + c, False)
        all_parts.extend(chunks)
    chunks, tail = sentences(tail, True)
    all_parts.extend(chunks)
    assert not tail and "".join(all_parts) == text
    assert max(map(len, all_parts)) <= 64


def test_long_read():
    noop = lambda: None
    a = SimpleNamespace(mic=None, allowed=lambda mid: True, silence=noop,
                        player=SimpleNamespace(stop=noop), pump=noop,
                        s=SimpleNamespace(rows=lambda *args: [], state={"revision": 0}))
    text = "大海的颜色会随着天气改变。" * 30 + "这是最后一句。"
    Audio.read(a, dict(id=1, content=text))
    assert "".join(a.queue) == text


def test_fast_mode():
    cfg = defaults() | dict(fast_voice=True, ref="custom.wav", prompt="demo")
    assert Engine.voice_reference(SimpleNamespace(cfg=cfg)) == ("", "")
