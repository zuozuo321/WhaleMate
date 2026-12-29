"""只打包明确列出的源码和便携文件，排除本机缓存、数据库和配置副本。"""

import runpy
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

release = runpy.run_path(str(Path(__file__).resolve().parents[1] / "app/version.py"))
program, version = release["PROGRAM"], release["VERSION"]
base = Path(__file__).resolve().parents[1]
folders = (
    "app",
    "mobile",
    "assets",
    "config",
    "core",
    "database",
    "docs",
    "notices",
    "scripts",
    "services",
    "tests",
    "ui",
)
files = (
    "main.py",
    "README.md",
    "requirements.txt",
    "requirements-dev.txt",
    ".gitignore",
    "pyproject.toml",
    "PROJECT_STATUS.md",
)


def source_files():
    """仅分发源码、素材、文档和许可，保留本机历史运行日志。"""
    yield from (base / name for name in files)
    for name in folders:
        for path in sorted((base / name).rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            # 旧回归测试的终端输出包含机器绝对路径，仅供本机排错。
            if name == "docs" and path.suffix.lower() == ".txt":
                continue
            if path.suffix.lower() in {
                ".py", ".ps1", ".qss", ".java", ".xml", ".json", ".md",
                ".txt", ".svg", ".ico", ".gif", ".png", ".jpg", ".jpeg",
            }:
                yield path


def pack(portable: bool):
    name = "Windows-x64" if portable else "Source"
    target = base / (f"WhaleMate-V{version}-" + name + ".zip")
    root = base / f"dist/{program}" if portable else base
    if portable:
        required = [
            f"{program}.exe", "Classroom.cmd", "23_使用说明.md",
            "licenses/lgpl-3.0.txt", "licenses/gpl-3.0.txt",
            "_internal/scripts/infer.py", "_internal/scripts/wm_lora.py",
            "_internal/assets/welcome.png", "_internal/ui/theme.qss",
        ]
    else:
        required = [*files, "app/version.py", "docs/23_使用说明.md", "scripts/wm_lora.py"]
    for name in required:
        if not (root / name).is_file():
            raise FileNotFoundError(root / name)
    paths = sorted(root.rglob("*")) if portable else source_files()
    with ZipFile(target, "w", compression=ZIP_DEFLATED, compresslevel=6) as z:
        for f in paths:
            if not f.is_file() or "__pycache__" in f.parts:
                continue
            # 仅保留 HTTPS 校验使用的公开根证书包，排除本机密钥和训练权重。
            relative = f.relative_to(root).as_posix()
            private_pem = f.suffix.lower() == ".pem" and relative != "_internal/certifi/cacert.pem"
            if private_pem or f.is_symlink() or f.name.lower().startswith(".env") or f.suffix.lower() in (
                ".db",
                ".sqlite",
                ".sqlite3",
                ".jsonl",
                ".log",
                ".env",
                ".pyc",
                ".key",
                ".keystore",
                ".jks",
                ".pfx",
                ".pth",
                ".ckpt",
            ):
                raise ValueError(f"不应打包此文件 {f.name}")
            z.write(f, f"WhaleMate-V{version}/" + relative)
    with ZipFile(target) as z:
        if z.testzip() is not None:
            raise ValueError("压缩包校验失败")
        for name in [*required, "README.md"]:
            z.getinfo(f"WhaleMate-V{version}/{name}")
        print(target.name, len(z.namelist()), target.stat().st_size)


if __name__ == "__main__":
    pack("--portable" in sys.argv)
