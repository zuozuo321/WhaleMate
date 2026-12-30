"""从受信任的模型目录装配独立运行包，不复制用户数据。"""

import shutil
import sys
from pathlib import Path

src, g, py, out, ff = map(Path, sys.argv[1:])
r = out / "Audio"
if r.exists():
    raise SystemExit("请指定不含 Audio 的新输出目录，避免混入历史文件。")
v = r / "runtime"
s = v / "Lib/site-packages"
seed = src / "xiaoqi_seedvc_env/Lib/site-packages"


def copy(a, b, only=None):
    if a.is_dir():
        for e in a.iterdir():
            if only is not None and e.name not in only:
                continue
            if (
                e.name == "testing_utils.py"
                and a.name == "transformers"
                or e.name == "models--Plachta--Seed-VC"
                and a.name == "hf_cache"
            ):
                continue
            if e.name in {
                "wetext",
                "__pycache__",
                ".git",
                ".cache",
                "out_test",
                "examples",
                "test",
                "tests",
                ".locks",
                "direct_url.json",
                ".env",
                "__editable__",
                "tts_infer.yaml",
                "wechatauto_logs",
            }:
                continue
            copy(e, b / e.name)
    elif (
        a.is_file()
        and not b.exists()
        and a.suffix.lower()
        not in {
            ".pyc",
            ".pdb",
            ".lib",
            ".whl",
            ".log",
            ".sqlite",
            ".db",
            ".ipynb",
            ".bat",
            ".cmd",
            ".ps1",
            ".pyo",
            ".h",
            ".hpp",
            ".obj",
            ".mp4",
        }
    ):
        b.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(a, b)


def subset(a, b, names):
    names = names.split()
    copy(
        a,
        b,
        {
            x.name
            for x in a.iterdir()
            if any(
                x.name == n or x.name.startswith(n + "-") and x.name.endswith(".dist-info")
                for n in names
            )
        },
    )


copy(
    py,
    v,
    {
        "python.exe",
        "python311.dll",
        "python3.dll",
        "LICENSE.txt",
        "vcruntime140.dll",
        "vcruntime140_1.dll",
        "DLLs",
    },
)
copy(
    py / "Lib",
    v / "Lib",
    {
        p.name
        for p in (py / "Lib").iterdir()
        if p.name not in ["site-packages", "ensurepip", "idlelib", "tkinter", "turtledemo", "venv"]
    },
)
(v / "python311._pth").write_text("Lib\nDLLs\nLib/site-packages\n.\n", encoding="ascii")
copy(ff, r / "bin", {"ffmpeg.exe", "ffprobe.exe"})
for k in [
    ".cache/torch/hub/checkpoints",
    ".cache/whisper/models--Systran--faster-whisper-small/snapshots",
]:
    copy(src / k, r / k)
k = "xiaoqi_singing/third_party/seed-vc"
copy(
    src / k,
    r / k,
    {
        "LICENSE",
        "README.md",
        "inference.py",
        "hf_utils.py",
        "checkpoints",
        "modules",
        "configs",
        "campplus_cn_common.bin",
        "optimizers.py",
    },
)
copy(
    g,
    r / "gsv",
    {
        "GPT-SoVITS-main",
        "deps",
        "chinese-hubert-base",
        "chinese-roberta-wwm-ext-large",
        "ref.wav",
        "yu_kaiyuan3-e15.ckpt",
        "yu_kaiyuan3_e5_s690_l32.pth",
    },
)
subset(py / "Lib/site-packages", s, "av av.libs ctranslate2 faster_whisper flatbuffers onnxruntime")
subset(
    src / "cosyvoice_env/Lib/site-packages",
    r / "gsv/overlay",
    "transformers tokenizers huggingface_hub lightning lightning_utilities torchmetrics pytorch_lightning pandas pytz einx frozendict x_transformers loguru pydantic pydantic_core annotated_types typing_inspection aiohttp aiohappyeyeballs aiosignal frozenlist multidict propcache yarl attrs attr importlib_metadata zipp",
)
copy(
    seed,
    s,
    {
        x.name
        for x in seed.iterdir()
        if not x.name.startswith(
            (
                "pip",
                "yt_dlp",
                ".",
                "typing.py",
                "typing-",
                "aliyun",
                "oss2",
                "Crypto",
                "modelscope",
                "funasr",
                "google_auth",
                "tensorboard_data_server",
            )
        )
        and x.suffix != ".pth"
    },
)


copy(
    src / "CosyVoice2-0.5B",
    r / "CosyVoice2-0.5B",
    {
        "README.md",
        "campplus.onnx",
        "configuration.json",
        "cosyvoice2.yaml",
        "flow.pt",
        "hift.pt",
        "llm.pt",
        "speech_tokenizer_v2.onnx",
        "CosyVoice-BlankEN",
    },
)
k = "third_party/CosyVoice"
copy(src / k, r / k, {"cosyvoice", "LICENSE", "README.md", "requirements.txt"})
k += "/third_party/Matcha-TTS"
copy(src / k, r / k, {"matcha", "LICENSE", "README.md"})
subset(
    src / "cosyvoice_env/Lib/site-packages",
    r / "gsv/overlay",
    "modelscope hyperpyyaml ruamel ruamel_yaml ruamel_yaml_clib _ruamel_yaml.cp311-win_amd64.pyd whisper openai_whisper conformer tiktoken tiktoken_ext inflect more_itertools typeguard diffusers wetext pynini kaldifst pyworld onnx httpx httpcore h11 anyio sniffio idna",
)
copy(ff.parent / "LICENSE", r / "bin/LICENSE")

subset(
    src / "cosyvoice_env/Lib/site-packages",
    r / "gsv/overlay",
    "lightning_fabric _pynini.cp311-win_amd64.pyd _pywrapfst.cp311-win_amd64.pyd",
)

subset(
    src / "cosyvoice_env/Lib/site-packages",
    r / "gsv/overlay",
    "win32_setctime pyreadline3 annotated_doc fastapi starlette python_multipart multipart",
)

subset(
    src / "cosyvoice_env/Lib/site-packages",
    r / "gsv/overlay",
    "gdown bs4 beautifulsoup4 soupsieve socks.py PySocks wget.py wget",
)

subset(src / "cosyvoice_env/Lib/site-packages", r / "gsv/overlay", "pyarrow")

print("Audio components ready")
