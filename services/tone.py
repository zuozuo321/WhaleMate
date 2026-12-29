"""只处理说话音轨。各项为零时完全绕过，方便与原声比较。"""
import wave
import audioop

PRESETS = {
    "原始合成": (0, 0, 0, 0, 0, 0),
    "轻柔夜话": (-1, -6, -2, 2, -2, 100),
    "清亮元气": (1, 4, 2, 0, 2, 30),
    "松弛日常": (0, -3, -1, 1, -1, 55),
}


def filters(values):
    pitch, pace, bright, warm, accent, pause = values
    chain = []
    if pitch:
        chain.append(f"rubberband=pitch={2**(pitch/12):.7f}:formant=preserved")
    if pace:
        chain.append(f"atempo={1+pace/100:.3f}")
    if bright:
        chain.append(f"treble=f=3800:g={bright}")
    if warm:
        chain.append(f"bass=f=250:g={warm}")
    if accent:
        # 在 -24 dB 附近改变强弱音节反差，不推断文字的语义重音。
        chain.append(f"compand=attacks=0.015:decays=0.12:points=-90/-90|-36/{-36-accent}|-12/{-12+accent}|0/0:volume=-24")
    if chain:
        chain.append("alimiter=limit=0.96:level=false:latency=true")
    return ",".join(chain)


def extend_gaps(src, dst, ms: int):
    """10 ms 一帧，仅延长句中已有的连续低能量区，避免硬切字音。"""
    with wave.open(str(src)) as r, wave.open(str(dst), "wb") as w:
        w.setparams(r.getparams())
        rate = r.getframerate()
        width = r.getsampwidth()
        quiet = voiced = 0
        while frame := r.readframes(rate // 100):
            if audioop.rms(frame, width) < 120:
                quiet += 1
            else:
                if voiced >= 15 and quiet >= 12:
                    w.writeframesraw(bytes(rate * ms // 1000 * width * r.getnchannels()))
                    voiced = 0
                voiced += 1
                quiet = 0
            w.writeframesraw(frame)


def shape(engine, source, values):
    chain = filters(values)
    if chain:
        dest = engine.work / "tone.wav"
        try:
            engine.ff("-i", source, "-af", chain, "-c:a", "pcm_s16le", dest)
        except ValueError as exc:
            raise ValueError("调音失败，请检查 FFmpeg 滤镜支持，或先将音高归零") from exc
        source = dest
    if values[-1]:
        dest = engine.work / "phrased.wav"
        extend_gaps(source, dest, values[-1])
        source = dest
    engine.validate(source)
    return source

def protect_ending(source, minimum_ms: int = 900):
    """保留所有原始采样，只补足尾部静音，给声卡和蓝牙设备留出排空时间。"""
    with wave.open(str(source), "rb") as r:
        rate, width, channels = r.getframerate(), r.getsampwidth(), r.getnchannels()
        frames = r.getnframes()
        step = max(1, rate // 100)
        needed = rate * minimum_ms // 1000
        silent = 0
        while silent < needed and silent + step <= frames:
            r.setpos(frames - silent - step)
            if audioop.max(r.readframes(step), width) != 0:
                break
            silent += step
        if silent >= needed:
            return source
        dst = source.with_name(source.stem + "-complete.wav")
        r.rewind()
        with wave.open(str(dst), "wb") as out:
            out.setparams(r.getparams())
            while block := r.readframes(32768):
                out.writeframesraw(block)
            out.writeframes(bytes((needed - silent) * width * channels))
    return dst
