"""独立音频进程。仅接受已选文件，不加载旧机器人入口。"""

import json
import os
import runpy
import sys
from pathlib import Path

worker = sys.argv[1] == "--worker"
def requests():
    for line in sys.stdin.buffer:
        path = Path(line.decode("utf8").rstrip())
        yield json.loads(path.read_text(encoding="utf8"))
        path.with_suffix(".done").touch()

jobs = requests() if worker else iter([json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))])
d = next(jobs)

def serve(fn):
    global d
    while True:
        if not d.get("warmup") or d["task"] == "tts":
            fn(d)
        d = None
        d = next(jobs, None)
        if d is None:
            break



def offline(event, args):
    if event in ("socket.connect", "socket.getaddrinfo"):
        raise OSError("offline")


sys.addaudithook(offline)
os.environ.update(
    HF_HUB_OFFLINE="1",
    TRANSFORMERS_OFFLINE="1",
    HF_DATASETS_OFFLINE="1",
    MODELSCOPE_OFFLINE="1",
    MODELSCOPE_CACHE=os.getcwd(),
    TORCH_HOME=os.getcwd(),
    XDG_CACHE_HOME=os.getcwd(),
    HF_HOME=os.getcwd(),
    HF_HUB_DISABLE_TELEMETRY="1",
)
root = Path(d["root"])
task = d["task"]
out = Path(d["out"])
# 嵌入式 Python 使用独立模块搜索路径，避免读取用户安装的包。
if (root / "runtime/python311._pth").is_file():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if task == "tts":
        sys.path.insert(0, str(root / "gsv/overlay"))
    os.environ["PATH"] = str(root / "bin") + os.pathsep + os.environ["PATH"]
    os.environ["NUMBA_CACHE_DIR"] = str(Path.cwd() / "numba")
if task == "asr":
    from faster_whisper import WhisperModel

    folder = next(
        (root / ".cache/whisper/models--Systran--faster-whisper-small/snapshots").glob(
            "*/model.bin"
        )
    ).parent
    model = WhisperModel(str(folder), device="cpu", compute_type="int8", local_files_only=True)
    def process(d):
        out = Path(d["out"])
        seg, _ = model.transcribe(
            d["src"], language="zh", beam_size=2, hotwords=d.get("hot", ""), condition_on_previous_text=False
        )
        seg = list(seg)
        out.write_text(
            json.dumps(["".join(t.text for t in seg), min((t.avg_logprob for t in seg), default=-10)]),
            encoding="utf8",
        )
    serve(process)
elif task == "tts" and d.get("gsv_dir"):
    # 独立常驻进程，推理只读本机已下载模型。
    base = Path(d["gsv_dir"])
    src = base / "GPT-SoVITS-main"
    os.chdir(src)
    os.environ.update(TORCH_FORCE_WEIGHTS_ONLY_LOAD="1", version="v5turbo")
    sys.path[:0] = [str(base / "deps"), str(src), str(src / "GPT_SoVITS")]
    if (root / "bin/ffmpeg.exe").is_file():
        from tools import portable_runtime
        portable_runtime.FFMPEG_EXE = root / "bin/ffmpeg.exe"
    import jieba
    import jieba.posseg
    sys.modules["jieba_fast"] = jieba
    sys.modules["jieba_fast.posseg"] = jieba.posseg
    from TTS_infer_pack.TTS import TTS, TTS_Config
    import torch
    # split-lang 默认会下载大型语言识别库，离线进程只用自带的轻量库。
    import fast_langdetect
    detect_local = fast_langdetect.detect

    def offline_detect(text, model=None, **options):
        return detect_local(text, model="lite", **options)

    fast_langdetect.detect = offline_detect
    from utils import HParams
    torch.serialization.add_safe_globals([HParams])
    import soundfile

    config = dict(
        device="cuda", is_half=True, version="v5turbo",
        t2s_weights_path=str(base / "yu_kaiyuan3-e15.ckpt"),
        vits_weights_path=str(base / "yu_kaiyuan3_e5_s690_l32.pth"),
        bert_base_path=str(base / "chinese-roberta-wwm-ext-large"),
        cnhuhbert_base_path=str(base / "chinese-hubert-base"),
    )
    from importlib import import_module
    from wm_lora import VoiceAdapter

    adapter = VoiceAdapter(torch)
    with adapter.observe(import_module("TTS_infer_pack.TTS")):
        synth = TTS(TTS_Config({"custom": config}))

    primed = False

    def process(d):
        global primed
        if d.get("warmup"):
            return
        adapter.select(d.get("lora", 100))
        inputs = dict(
            text=d["text"], text_lang="all_zh", prompt_lang="all_zh",
            prompt_text=d["prompt"], ref_audio_path=d["ref"], seed=42,
            text_split_method="cut0", sample_steps=4, speed_factor=d.get("speed", 1),
        )
        # V5 首次 CUDA 图初始化与后续合成可能略有差异。盲听前先走完一次，结果不展示。
        if d.get("calibrate") and not primed:
            list(synth.run(inputs.copy()))
        primed = True
        with soundfile.SoundFile(d["out"], "w", 48000, 1) as track:
            for rate, samples in synth.run(inputs):
                if rate != track.samplerate:
                    raise ValueError("V5 输出采样率异常")
                track.write(samples)

    serve(process)
elif task == "tts":
    base = root / "third_party/CosyVoice"
    sys.path[:0] = [str(base), str(base / "third_party/Matcha-TTS")]
    import soundfile
    import torch
    from cosyvoice.cli.cosyvoice import CosyVoice2

    m = CosyVoice2(
        str(root / "CosyVoice2-0.5B"), load_jit=False, load_trt=False, load_vllm=False, fp16=True
    )
    # 只缓存最近一个参考的特征，不保存到模型目录。
    last_voice = None
    def process(d):
        global last_voice
        out = Path(d["out"])
        key = (d["ref"], Path(d["ref"]).stat().st_mtime_ns, d["prompt"])
        if last_voice != key:
            m.add_zero_shot_spk(d["prompt"], d["ref"], "whalemate_local")
            last_voice = key
        if d.get("warmup"):
            return
        # 常驻进程会延续上一次推理的随机状态，每个语音片段都重新设种子。
        from cosyvoice.utils.common import set_all_random_seed
        options = dict(stream=False, speed=d.get("speed", 1.0), zero_shot_spk_id="whalemate_local")
        anchor = m.frontend.spk2info["whalemate_local"]["flow_embedding"]
        best, best_score = None, -2
        # 与固定参考比较，避免以上一句为基准导致音色逐句漂移。
        for seed in (42, 137, 2026):
            set_all_random_seed(seed)
            if d["prompt"]:
                pieces = m.inference_zero_shot(d["text"], d["prompt"], d["ref"], **options)
            else:
                pieces = m.inference_cross_lingual(d["text"], d["ref"], **options)
            audio = torch.cat([p["tts_speech"] for p in pieces], -1).cpu().flatten().numpy()
            if not d.get("match_voice", True) or len(audio) < m.sample_rate:
                if best is None:
                    best = audio
                break
            soundfile.write(str(out), audio, m.sample_rate)
            vector = m.frontend._extract_spk_embedding(str(out))
            score = torch.nn.functional.cosine_similarity(anchor.float(), vector.float()).item()
            if best is None or score > best_score:
                best, best_score = audio, score
            if score >= 0.70 or len(audio) > m.sample_rate * 10:
                break
        soundfile.write(str(out), best, m.sample_rate)
    serve(process)
elif task == "split":
    os.environ["TORCH_HOME"] = str(root / ".cache/torch")
    sys.argv = ["demucs", "--two-stems=vocals", "-n", "htdemucs", "-o", str(out), d["src"]]
    runpy.run_module("demucs", run_name="__main__")
elif task == "sing":
    base = root / "xiaoqi_singing/third_party/seed-vc"
    os.environ["HF_HUB_CACHE"] = str(base / "checkpoints/hf_cache")
    os.environ["HUGGINGFACE_HUB_CACHE"] = os.environ["HF_HUB_CACHE"]
    sys.path.insert(0, str(base))
    os.chdir(base)
    sys.argv = [
        "inference.py",
        "--source",
        d["src"],
        "--target",
        d["ref"],
        "--output",
        str(out),
        "--diffusion-steps",
        str(d.get("steps", 20)),
        "--length-adjust",
        "1.0",
        "--inference-cfg-rate",
        str(d.get("cfg_rate", 0.7)),
        "--f0-condition",
        "True",
        "--auto-f0-adjust",
        str(bool(d.get("auto_f0", False))),
        "--semi-tone-shift",
        str(d.get("shift", 0)),
        "--fp16",
        "True",
    ]
    runpy.run_path(str(base / "inference.py"), run_name="__main__")
