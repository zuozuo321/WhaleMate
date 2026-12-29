"""将本地发行包自带许可与版权说明归档。"""

import runpy
import shutil
import sys
from importlib.metadata import distributions
from pathlib import Path

base = Path(__file__).resolve().parents[1]
release = runpy.run_path(str(base / "app/version.py"))
program, version = release["PROGRAM"], release["VERSION"]
out = base / "dist" / program / "licenses"
out.mkdir(exist_ok=True)
for d in distributions():
    name = d.metadata["Name"]
    if name.lower() in (
        "ruff",
        "pytest",
        "pip",
        "python-docx",
        "pygments",
        "lxml",
        "pluggy",
        "iniconfig",
    ):
        continue
    for f in d.files or ():
        if f.name.lower().startswith(
            ("license", "copying", "notice", "copyright", "lgpl", "gpl", "agpl")
        ) and not f.name.endswith((".py", ".pyc")):
            path = Path(d.locate_file(f))
            if path.is_file():
                dest = out / name / f.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest)
src = Path(sys.base_prefix) / "LICENSE.txt"
if src.exists():
    shutil.copyfile(src, out / "Python.txt")
for f in (base / "notices").glob("*.txt"):
    shutil.copyfile(f, out / f.name)
