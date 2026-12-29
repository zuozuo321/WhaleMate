import json
import os
import sys
from pathlib import Path

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))


def config(name: str) -> dict:
    return json.loads((ROOT / "config" / (name + ".json")).read_text(encoding="utf-8"))


def data_dir(mode: str) -> Path:
    path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "WhaleMateV21" / mode
    path.mkdir(parents=True, exist_ok=True)
    return path
