"""音频工作线程专用。翻唱前释放常驻语音模型，缓存不含对话。"""

import audioop
import sys
import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
import wave
from pathlib import Path

from app.paths import ROOT
from services.model_worker import WORKERS
from core.sound import SPEED, spoken

GPU = threading.Lock()
SPEECH = threading.Event()
SCRIPTS = ROOT / "scripts"
TASKS = {
    "asr": "Whisper",
    "tts": "CosyVoice2",
    "split": "Demucs",
    "sing": "Seed-VC",
    "sys": "Windows 语音",
}


def fingerprint(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def signature(*parts):
    return hashlib.sha256(json.dumps(parts, default=str).encode()).hexdigest()


def singing_profile(cfg, song):
    """旧机器人常规模式以整段人声中位音高做一次自动调整。"""
    legacy = cfg.get("sing_style", 0) == 0 and bool(cfg.get("target"))
    return dict(
        legacy=legacy,
        steps=50 if legacy else song["steps"],
        shift=0 if legacy else song["shift"],
        cfg_rate=0.85 if legacy else 0.70,
        auto_f0=legacy,
    )


def model_base(executable: Path, frozen: bool) -> Path:
    """源码构建的 dist/程序名 使用本项目目录，单独解压时只看程序旁边。"""
    if not frozen:
        return ROOT
    folder = executable.parent
    return folder.parent.parent if folder.parent.name.casefold() == "dist" else folder


def portable_defaults(folder, saved):
    """离线包随程序移动。旧包自带路径更新，用户自选参考保留。"""
    root = folder / "Audio"
    exe = root / "runtime/python.exe"
    if not exe.is_file():
        return saved
    cfg = saved.copy()
    old = Path(cfg.get("root", str(root)))
    if not cfg.get("target") or Path(cfg["target"]) == old / "gsv/ref.wav":
        cfg["target"] = str(root / "gsv/ref.wav")
    if "ref" not in saved or Path(cfg.get("ref", "")) == old / "gsv/ref.wav":
        cfg.update(ref=str(root / "gsv/ref.wav"), prompt="目前模型已开源在魔搭社区，大家可以前往下载。")
    cfg.update(root=str(root), python=str(exe), gsv_dir=str(root / "gsv"))
    cfg.setdefault("gsv", not cfg.get("fast_voice") and not cfg.get("ref"))
    return cfg


def defaults(saved=None):
    initial = _standard_defaults()
    if not saved and getattr(sys, "frozen", False):
        folder = Path(sys.executable).resolve().parent
        if (folder / "Audio/runtime/python.exe").is_file():
            initial.pop("ref")
            initial["gsv"] = True
    if saved:
        initial.update(saved)
    return portable_defaults(Path(sys.executable).resolve().parent, initial) if getattr(sys, "frozen", False) else initial


def _standard_defaults():
    return dict(
        root=os.getenv("WHALEMATE_AUDIO_ROOT", "D:/Xiaoqi"),
        python=str(
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Python/Python311/python.exe"
        ),
        gsv_dir=str(model_base(Path(sys.executable).resolve(), getattr(sys, "frozen", False)) / "build/gsv"),
        lora=100,
        ref="",
        prompt="",
        target="",
        hot="STM32 PID TIM8 UART4",
        mode=2,
        volume=65,
        rate=100,
        limit=2048,
        device="",
        quiet="",
    )


def paths(cfg):
    r = Path(cfg["root"])
    runtime = r / "runtime/python.exe"
    if runtime.is_file():
        return dict(asr=Path(cfg["python"]), tts=runtime, split=runtime, sing=runtime)
    return dict(
        asr=Path(cfg["python"]),
        tts=r / "cosyvoice_env/python.exe",
        split=r / "xiaoqi_singing_env/Scripts/python.exe",
        sing=r / "xiaoqi_seedvc_env/Scripts/python.exe",
    )


def models(cfg):
    r = Path(cfg["root"])
    return dict(
        asr=r / ".cache/whisper/models--Systran--faster-whisper-small/snapshots",
        tts=r / "CosyVoice2-0.5B",
        split=r / ".cache/torch/hub/checkpoints",
        sing=r / "xiaoqi_singing/third_party/seed-vc/checkpoints",
    )


def prune(cache, limit, keep=()):
    total = 0
    for f in sorted(cache.glob("*.wav"), key=lambda f: f.stat().st_mtime, reverse=True):
        total += f.stat().st_size
        if total > limit * 1024**2 and f not in keep:
            try:
                f.unlink()
            except PermissionError:
                continue


class NoVocals(ValueError):
    """当前区间没有可用于转换的人声。"""


class Engine:
    def __init__(self, cfg, work, stop, status):
        self.cfg, self.work, self.stop, self.status = cfg, work, stop, status
        self.cache = work.parent / "tracks"
        self.cache.mkdir(exist_ok=True)
        self.deadline = time.monotonic() + 3600

    def check(self):
        if self.stop.is_set():
            raise InterruptedError
        if time.monotonic() > self.deadline:
            raise ValueError("任务超时，请缩短片段")

    def run(self, *args, timeout=90):
        self.check()
        env = os.environ.copy()
        for k in list(env):
            if any(
                x in k.upper()
                for x in ("KEY", "SECRET", "TOKEN", "PASSWORD", "PYTHONHOME", "PYTHONPATH", "_PYI_")
            ):
                env.pop(k)
        env.update(
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONUTF8="1",
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
        )
        # 只传参数列表。轮询 communicate，避免管道写满。
        with subprocess.Popen(
            list(map(str, args)),
            cwd=self.work,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as p:
            until = time.monotonic() + timeout
            try:
                while True:
                    self.check()
                    if time.monotonic() > until:
                        raise ValueError("进程超时，请检查模型和显存")
                    try:
                        out = p.communicate(timeout=0.15)[0]
                        break
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
            if p.returncode:
                raise ValueError("运行失败，请检查依赖、模型或音频格式")
            return out

    def inspect(self):
        report = []
        if self.cfg.get("gsv"):
            base = Path(self.cfg["gsv_dir"])
            required = ("ref.wav", "yu_kaiyuan3-e15.ckpt", "yu_kaiyuan3_e5_s690_l32.pth",
                        "GPT-SoVITS-main/GPT_SoVITS/pretrained_models/gsv-v5-pretrained/s2Gv5turbo.pth",
                        "GPT-SoVITS-main/GPT_SoVITS/pretrained_models/gsv-v5-pretrained/vocoder.pth",
                        "chinese-roberta-wwm-ext-large/pytorch_model.bin", "chinese-hubert-base/pytorch_model.bin")
            missing = [Path(f).name for f in required if not (base / f).is_file()]
            report.append("V5 · " + ("缺少 " + "、".join(missing) if missing else "权重与参考已找到，请试听"))

        for exe in ("ffmpeg", "ffprobe", "nvidia-smi", "powershell.exe"):
            report.append(exe + " · " + ("已找到" if shutil.which(exe) else "未找到，请检查 PATH"))
        for k, exe in paths(self.cfg).items():
            folder = models(self.cfg)[k]
            result = "未配置，请检查资源根目录和解释器"
            pattern = dict(asr="model.bin", tts="llm.pt", split="*.th", sing="*.pth")[k]
            if exe.is_file() and folder.is_dir() and next(folder.rglob(pattern), None):
                mod = dict(
                    asr="faster_whisper",
                    tts="cosyvoice.cli.cosyvoice",
                    split="demucs",
                    sing="torch,librosa,transformers",
                )[k]
                base = Path(self.cfg["root"]) / "third_party/CosyVoice"
                extra = [str(base), str(base / "third_party/Matcha-TTS")]
                if k == "tts" and (exe.parent / "python311._pth").is_file():
                    extra.insert(0, str(Path(self.cfg["root"]) / "gsv/overlay"))
                try:
                    self.run(
                        exe,
                        "-c",
                        f"import sys;sys.path[:0]={extra!r};import {mod}",
                    )
                    result = "文件已找到 · 依赖可导入，推理需实际试用"
                except (ValueError, OSError):
                    result = "文件已找到 · 导入失败，请修复独立环境"
            report.append(TASKS[k] + " · " + result)
        return "\n".join(report)

    def infer(self, k, out, **kw):
        gsv = k == "tts" and self.cfg.get("gsv", False)
        name = "GPT-SoVITS V5 Turbo" if gsv else TASKS[k]
        if gsv:
            kw["gsv_dir"] = str(Path(self.cfg["gsv_dir"]).resolve())
            kw["calibrate"] = self.cfg.get("calibrate", False)
            kw["lora"] = int(self.cfg.get("lora", 100))
            if not 0 <= kw["lora"] <= 120:
                raise ValueError("LoRA 强度应在 0 到 120 之间")
        if k != "sys" and (not paths(self.cfg)[k].is_file() or (not gsv and not models(self.cfg)[k].is_dir())):
            raise ValueError(name + " 未配置，请打开声音与音乐检查路径")
        job = self.work / "request.json"
        job.write_text(
            json.dumps(dict(task=k, root=self.cfg["root"], out=out, **kw), default=str),
            encoding="utf8",
        )
        heavy = k in ("tts", "split", "sing")
        cmd = (
            ["powershell.exe", "-NoProfile", "-File", SCRIPTS / "voice.ps1"]
            if k == "sys"
            else [paths(self.cfg)[k], SCRIPTS / "infer.py"]
        )
        if k != "sys" and (cmd[0].parent / "python311._pth").is_file():
            cmd[1:1] = ["-B", "-X", "utf8"]
        key = (str(cmd[0]), str(self.cfg["root"]), kw.get("gsv_dir", ""))
        locked = False
        try:
            if heavy:
                self.status("等待显存 · " + name)
                if k == "tts":
                    SPEECH.set()
                end = time.monotonic() + 180
                while True:
                    self.check()
                    if time.monotonic() > end:
                        raise ValueError("显存忙，请稍后重试")
                    if k != "tts" and SPEECH.is_set():
                        time.sleep(0.2)
                        continue
                    if not GPU.acquire(timeout=0.2):
                        continue
                    locked = True
                    if k != "tts" or not WORKERS["tts"].alive(key):
                        WORKERS["tts"].close()
                    elif WORKERS["tts"].alive(key):
                        break
                    if not shutil.which("nvidia-smi"):
                        break
                    free = int(
                        self.run(
                            "nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"
                        ).splitlines()[0]
                    )
                    if free >= dict(tts=4400, sing=4800, split=2300)[k]:
                        break
                    GPU.release()
                    locked = False
                    time.sleep(0.6)
            self.status(name + " · 处理中")
            if k in WORKERS:
                WORKERS[k].request(key, cmd, job, self.check, self.status)
            else:
                self.run(*cmd, job, timeout=1800)
            self.status(name + " · 进程完成")
        except (ValueError, OSError) as e:
            raise ValueError(
                name + " · " + (str(e) if isinstance(e, ValueError) else "请检查环境路径")
            ) from e
        finally:
            if locked:
                GPU.release()
            if k == "tts":
                SPEECH.clear()
            job.unlink(missing_ok=True)

    def probe(self, path):
        if not Path(path).is_file():
            raise ValueError("文件已移动，请重新选择")
        data = json.loads(
            self.run(
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=codec_name:format=duration",
                "-of",
                "json",
                path,
            )
        )
        if not data.get("streams"):
            raise ValueError("无音轨")
        seconds = float(data["format"]["duration"])
        if not 0.1 < seconds < 14400:
            raise ValueError("时长不支持")
        return seconds

    def ff(self, *args):
        self.run("ffmpeg", "-nostdin", "-loglevel", "error", "-y", *args, timeout=300)

    def validate(self, path, duration=None):
        with wave.open(str(path)) as w:
            length = w.getnframes() / w.getframerate()
            if not length or duration and abs(length - duration) > 0.15:
                raise ValueError("音轨长度异常")
            peak = frames = 0
            while block := w.readframes(44100):
                frames += len(block)
                peak = max(peak, audioop.max(block, w.getsampwidth()))
            if frames != w.getnframes() * w.getsampwidth() * w.getnchannels() or peak < 80:
                raise ValueError("音轨静音或残缺")
        return length

    def recognize(self, path, params=()):
        wav = self.work / "input.wav"
        self.ff(
            *params, "-i", path, "-t", "61", "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", wav
        )
        duration = self.validate(wav)
        if not 0.35 <= duration <= 60.1:
            raise ValueError("请录制 0.35 到 60 秒")
        with wave.open(str(wav)) as w:
            data = w.readframes(w.getnframes())
        voiced = [i for i in range(0, len(data), 640) if audioop.rms(data[i : i + 640], 2) > 150]
        if len(voiced) < 9:
            raise ValueError("音量太低，请靠近麦克风")
        with wave.open(str(wav), "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", ""))
            w.writeframes(data[max(0, voiced[0] - 6400) : voiced[-1] + 7040])
        if params and Path(path) == self.work / "mic.raw":
            Path(path).unlink(missing_ok=True)
        result = self.work / "words.json"
        self.infer("asr", result, src=wav, hot=self.cfg["hot"])
        text, confidence = json.loads(result.read_text(encoding="utf8"))
        if not text.strip():
            raise ValueError("未识别到文字，请重录")
        self.status("Whisper 推理通过")
        return text.strip(), confidence, wav, audioop.max(data, 2) >= 32760

    def voice_reference(self):
        if self.cfg.get("fast_voice"):
            return "", ""
        if self.cfg.get("gsv"):
            folder = Path(self.cfg["gsv_dir"])
            if not (folder / "ref.wav").is_file():
                raise ValueError("请在声音与音乐中配置 V5 模型目录")
            return str(folder / "ref.wav"), "目前模型已开源在魔搭社区，大家可以前往下载。"
        ref = self.cfg["ref"]
        prompt = self.cfg["prompt"].strip() if ref else ""
        # 只自动复用本机已配置的大肥鱼参考，不把任意歌曲当作说话音色。
        original = Path(self.cfg["root"]) / "xiaoqi_reference_16k.wav"
        if not ref and original.is_file() and Path(self.cfg["target"]) == original:
            ref = str(original)
        return ref, prompt

    def warmup(self, kind):
        ref, prompt = self.voice_reference()
        if kind == "tts" and not ref:
            return
        if paths(self.cfg)[kind].is_file() and models(self.cfg)[kind].is_dir():
            self.infer(kind, self.work / "warm", warmup=True, ref=ref, prompt=prompt)

    def speak(self, text, mood):
        out = self.work / "reply.wav"
        ref, prompt = self.voice_reference()
        text = spoken(text)
        if not self.cfg.get("expressive", False):
            mood = "NEUTRAL"
        if mood == "CARING":
            text = text.replace("，", "， ")
        if not text:
            raise ValueError("没有适合朗读的文字")
        # 流式分段可能在逗号或无标点处结束，给模型一个明确的句末。
        if text[-1] not in "。！？!?….":
            text = text.rstrip("，、,；;：:") + "。"
        if ref and not 2 <= self.probe(ref) <= 30:
            raise ValueError("请选择 2–30 秒干净语音")
        self.infer(
            "tts" if ref else "sys",
            out,
            text=text,
            speed=SPEED.get(mood, 1),
            match_voice=self.cfg.get("match_voice", True),
            ref=ref,
            prompt=prompt,
        )
        self.validate(out)
        title = "GPT-SoVITS V5 Turbo" if self.cfg.get("gsv") and ref else "CosyVoice2" if ref else "Windows 语音"
        self.status(title + " 推理通过")
        if any(self.cfg.get("tone", [])):
            from services.tone import shape
            out = shape(self, out, self.cfg["tone"])
        from services.tone import protect_ending
        return protect_ending(out)

    def publish(self, src, key, duration):
        self.validate(src, duration)
        dest = self.cache / (key + ".wav")
        self.check()
        os.replace(src, dest)
        return dest

    def hit(self, key, duration):
        f = self.cache / (key + ".wav")
        try:
            self.validate(f, duration)
        except (OSError, ValueError, wave.Error, EOFError):
            return None
        return f

    def make_preview(self, song, start, end, gain, force, auto):
        starts = [start]
        if auto:
            starts.extend(s for s in [25, 50] if s + 5 <= song["duration"])
        for i, lo in enumerate(starts):
            self.check()
            hi = min(song["duration"], lo + end - start)
            if i:
                self.status(f"上一段人声太弱，尝试从第 {lo} 秒开始…")
            try:
                return self.make(song, lo, hi, gain, force), (lo, hi)
            except NoVocals:
                if i + 1 == len(starts):
                    raise

    def make(self, song, start, end, gain, force=False):
        if not song.get("authorized"):
            raise ValueError("请先确认音源授权")
        src = Path(song["src"])
        target = self.cfg["target"]
        if not target:
            self.status("未设置歌唱参考 · 正在生成系统合成音色")
            target = self.work / "default-voice.wav"
            self.infer("sys", target, text="你好，我是大肥鱼。今天的海面很安静，远处传来了歌声。")
        if not 2 <= self.probe(target) <= 30:
            raise ValueError("歌唱参考应为 2–30 秒")
        dur = end - start
        if start < 0 or dur < 1 or end > self.probe(src) + 0.05:
            raise ValueError("请重新选择片段范围")
        if shutil.disk_usage(self.work).free < dur * 2000000 + 100000000:
            raise ValueError("磁盘空间不足")
        self.status("核对音源与模型")

        def version(k):
            base = models(self.cfg)[k]
            return [
                (f.name, f.stat().st_size, f.stat().st_mtime_ns)
                for f in sorted(base.rglob("*"))
                if f.suffix in (".pt", ".pth", ".th", ".safetensors", ".bin")
            ]

        mixed = song["type"] == "混音"
        key = signature(fingerprint(src), start, end, mixed, version("split") if mixed else "", 2)

        def cut(path, name):
            out = self.work / name
            self.ff(
                "-ss",
                start,
                "-i",
                path,
                "-t",
                dur,
                "-ar",
                44100,
                "-ac",
                2,
                "-c:a",
                "pcm_s16le",
                out,
            )
            self.validate(out, dur)
            return out

        voice = self.hit(key, dur)
        bed = self.hit(key + "b", dur) if mixed else None
        if not voice or mixed and not bed:
            raw = cut(src, "source.wav")
            if mixed:
                folder = self.work / "split"
                self.infer("split", folder, src=raw)
                raw = next(folder.rglob("vocals.wav"))
                bed = self.publish(raw.with_name("no_vocals.wav"), key + "b", dur)
            try:
                voice = self.publish(raw, key, dur)
            except ValueError as exc:
                raise NoVocals("未检测到有效人声，请选择其他区间") from exc
            if mixed:
                self.status("Demucs 推理通过")
        if not mixed and song.get("bed"):
            bedkey = signature(key, fingerprint(song["bed"]))
            bed = self.hit(bedkey, dur) or self.publish(cut(song["bed"], "bed.wav"), bedkey, dur)
        profile = singing_profile(self.cfg, song)
        vc = signature("segments-3", key, fingerprint(target), profile, version("sing"))
        legacy = profile["legacy"]
        if legacy:
            self.status("微信版常规参数 · 50 步 · 自动音高 · CFG 0.85")
        vocal = None if force else self.hit(vc, dur)
        if not vocal:
            if legacy:
                aligned = self.convert_whole(voice, target, dur, profile)
            else:
                aligned = self.convert(voice, target, song, dur, vc, force)
            vocal = self.publish(aligned, vc, dur)
        else:
            self.status("复用转换人声")
        if not bed:
            prune(self.cache, self.cfg["limit"], (vocal,))
            return vocal, vocal
        mixkey = signature(vc, fingerprint(vocal), bed.name, gain, song["level"])
        mix = self.hit(mixkey, dur)
        if not mix:
            self.status("对齐伴奏 · 限峰混音")
            limiter = (
                "alimiter=limit=0.95:level=disabled:latency=1"
                if legacy
                else "alimiter=limit=0.94:latency=1"
            )
            level = 100 if legacy else song["level"]
            tmp = self.work / "final.wav"
            self.ff(
                "-i",
                vocal,
                "-i",
                bed,
                "-filter_complex",
                f"[0:a]volume={level / 100}[v];[1:a]volume={gain / 100}[a];[v][a]amix=inputs=2:duration=first:normalize=0,{limiter},afade=t=in:d=0.025,afade=t=out:st={dur - 0.05}:d=0.05",
                tmp,
            )
            mix = self.publish(tmp, mixkey, dur)
        prune(self.cache, self.cfg["limit"], (vocal, mix))
        return vocal, mix

    def convert_whole(self, voice, target, dur, profile):
        # 只送入一次，避免每 30 秒重新估计基准音高。模型内部自行滑窗。
        with wave.open(str(voice)) as w:
            if not any(
                audioop.rms(block, 2) >= 25 for block in iter(lambda: w.readframes(44100), b"")
            ):
                raise NoVocals("当前区间人声过弱")
        folder = self.work / "whole"
        self.infer("sing", folder, src=voice, ref=target, **profile)
        converted = next(folder.glob("*.wav"))
        if abs(self.probe(converted) - dur) > 0.35:
            raise ValueError("转换时长偏差过大")
        out = self.work / "whole-aligned.wav"
        self.ff(
            "-i",
            converted,
            "-af",
            f"aresample=44100,alimiter=limit=0.95:level=disabled:latency=1,apad,atrim=end_sample={round(dur * 44100)}",
            "-ac",
            2,
            out,
        )
        self.validate(out, dur)
        self.status("Seed-VC 推理通过")
        return out

    def convert(self, voice, target, song, dur, vc, force):
        """在原始采样轴上选低能量切点，每侧留 120 ms，上下段只重叠一次。"""
        rate = 44100
        total = round(dur * rate)
        cuts = [0]
        with wave.open(str(voice)) as w:
            while total - cuts[-1] > 34 * rate:
                center = cuts[-1] + 30 * rate

                def energy(i):
                    w.setpos(i)
                    return audioop.rms(w.readframes(rate // 20), 2)

                cuts.append(min(range(center - rate, center + rate, rate // 20), key=energy))
        cuts.append(total)
        parts = []
        voiced = False
        overlap = round(0.12 * rate)
        for i, (left, right) in enumerate(zip(cuts, cuts[1:])):
            self.check()
            lo = max(0, left - overlap)
            hi = min(total, right + overlap)
            length = (hi - lo) / rate
            self.status(f"转换片段 {i + 1} / {len(cuts) - 1}")
            key = signature(vc, lo, hi)
            part = None if force else self.hit(key, length)
            if not part:
                clip = self.work / f"part{i}.wav"
                self.ff("-ss", lo / rate, "-i", voice, "-t", length, clip)
                with wave.open(str(clip)) as w:
                    quiet = audioop.rms(w.readframes(w.getnframes()), 2) < 25
                if quiet:
                    silent = self.work / f"silent{i}.wav"
                    self.ff("-i", clip, "-af", "volume=0", silent)
                    parts.append(silent)
                    continue
                folder = self.work / f"converted{i}"
                self.infer(
                    "sing", folder, src=clip, ref=target, steps=song["steps"], shift=song["shift"]
                )
                converted = next(folder.glob("*.wav"))
                if abs(self.probe(converted) - length) > 0.35:
                    raise ValueError("转换时长偏差过大")
                aligned = self.work / f"aligned{i}.wav"
                self.ff(
                    "-i",
                    converted,
                    "-af",
                    f"aresample=44100,agate=threshold=0.003:ratio=2,apad,atrim=end_sample={hi - lo}",
                    "-ac",
                    2,
                    aligned,
                )
                part = self.publish(aligned, key, length)
                self.status("Seed-VC 推理通过")
            voiced = True
            parts.append(part)
        if not voiced:
            raise NoVocals("所选区间未发现足够人声，无法翻唱")
        args = []
        filters = []
        prev = "0:a"
        for i, path in enumerate(parts):
            args.extend(["-i", path])
            if i:
                filters.append(f"[{prev}][{i}:a]acrossfade=ns={2 * overlap}[x{i}]")
                prev = f"x{i}"
        filters.append(f"[{prev}]afade=t=in:d=0.025,afade=t=out:st={dur - 0.05}:d=0.05")
        final = self.work / "joined.wav"
        self.ff(*args, "-filter_complex", ";".join(filters), final)
        return final
