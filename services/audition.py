"""工坊试听任务。单独目录、单工作线程，候选只改变 LoRA，不改变任何聊天设置。"""
import random
import shutil
import wave
import audioop
from dataclasses import dataclass
from pathlib import Path

from services.tone import shape, protect_ending


@dataclass(frozen=True)
class Take:
    path: Path
    scale: int
    peaks: tuple
    seconds: float


def inspect_take(path: Path, scale: int, columns: int = 100) -> Take:
    """按时间等分，短音频也让最后一个样本落在最后一列。"""
    if type(columns) is not int or not 1 <= columns <= 2000:
        raise ValueError("波形列数应为 1 至 2000 的整数")
    with wave.open(str(path)) as w:
        width = w.getsampwidth()
        n = w.getnframes()
        if not n or not w.getframerate():
            raise ValueError("试听录音没有有效采样")
        peaks = []
        columns = min(n, columns)
        for index in range(columns):
            end = (index + 1) * n // columns
            count = end - w.tell()
            data = w.readframes(count)
            if len(data) != count * width * w.getnchannels():
                raise ValueError("试听录音不完整，请重新合成")
            peaks.append(audioop.max(data, width))
        maximum = max(1, *peaks)
        return Take(path, scale, tuple(v / maximum for v in peaks), n / w.getframerate())


def render(engine, text: str, values: list, scale: int, blind: bool):
    if blind and not engine.cfg.get("gsv"):
        raise ValueError("请先选择 GPT-SoVITS V5 Turbo")
    order = [70, 100, 115] if blind else [scale]
    if blind:
        random.SystemRandom().shuffle(order)
    # 试听使用单独的配置。异常或取消也要还原，否则后续可能沿用最后一档。
    saved = engine.cfg
    engine.cfg = dict(saved, tone=[], calibrate=blind)
    try:
        return _takes(engine, text, values, order, blind)
    finally:
        engine.cfg = saved


def _takes(engine, text, values, order, blind) -> list[Take]:
    takes = []
    for index, strength in enumerate(order):
        engine.check()
        engine.status(f"合成试听   {index+1} / {len(order)}")
        engine.cfg["lora"] = strength
        raw = engine.speak(text, "NEUTRAL")
        tuned = protect_ending(shape(engine, raw, values))
        engine.check()
        # speak 与 shape 重复使用同一工作文件名，逐一保留本轮候选。
        copied = engine.work / f"take-{index}.wav"
        shutil.copyfile(tuned, copied)
        takes.append(inspect_take(copied, strength))
        if not blind:
            takes.append(inspect_take(raw, strength))
    return takes
