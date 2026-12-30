"""为本机已生成的独立 ZIP 生成单文件校验、解压助手和 SHA-256 清单。"""

import hashlib
import sys
import zipfile
from pathlib import Path

HEADER = r"""@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "WMFILE=%~f0"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop';$lines=Get-Content -LiteralPath $env:WMFILE -Encoding ASCII; $rows=$lines | Where-Object {$_ -match '^::[a-f0-9]{64} '};if(!$rows){throw 'Missing checksums'};if(Test-Path -LiteralPath WhaleMate231){throw 'WhaleMate231 already exists. Choose an empty folder.'}; $tar=Join-Path $env:SystemRoot 'System32\tar.exe';if(!(Test-Path $tar)){throw 'Use a ZIP tool to extract all packages into the same folder.'};foreach($row in $rows){$hash,$file=$row.Substring(2).Split(' ');Write-Host Checking $file;$sha=[Security.Cryptography.SHA256]::Create();$stream=[IO.File]::OpenRead((Join-Path $PWD.Path $file));try{$actual=[BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','')}finally{$stream.Dispose();$sha.Dispose()};if($actual -ne $hash){throw ('Bad checksum: '+$file)}};$dir=New-Item -ItemType Directory -Path ('WM-'+[Guid]::NewGuid().ToString('N').Substring(0,8));foreach($row in $rows){$file=$row.Split(' ')[1];Write-Host Extracting $file; & $tar -xf $file -C $dir.FullName;if($LASTEXITCODE){throw ('Extraction failed: '+$file)}};Rename-Item -LiteralPath $dir.FullName -NewName WhaleMate231;Write-Host 'Ready. Open WhaleMate231\WhaleMateV231.exe'"
if errorlevel 1 (
 echo Installation stopped. Keep all WM231 ZIP files together in a short writable path.
 if not defined WM_NO_PAUSE pause
 exit /b 1
)
if not defined WM_NO_PAUSE pause
exit /b 0
"""


def generate(folder: Path):
    entries = set()
    checks = []
    for path in sorted(folder.glob("WM231-*.zip")):
        if not all(ch.isascii() and (ch.isalnum() or ch in "-.") for ch in path.name):
            raise ValueError(path.name)
        with zipfile.ZipFile(path) as archive:
            for item in archive.infolist():
                name = item.filename
                if name in entries or Path(name).is_absolute() or ".." in Path(name).parts:
                    raise ValueError(name)
                entries.add(name)
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        checks.append(f"{digest} {path.name}")
    for item in [
        "WhaleMateV231.exe",
        "Audio/runtime/python.exe",
        "Audio/gsv/ref.wav",
        "Audio/bin/ffmpeg.exe",
        "Audio/CosyVoice2-0.5B/llm.pt",
        "Audio/runtime/Lib/site-packages/torch/lib/torch_cuda.dll",
    ]:
        if item not in entries:
            raise ValueError("缺少 " + item)
    (folder / "SHA256SUMS.txt").write_text("\n".join(checks) + "\n", "ascii")
    script = HEADER + "".join("::" + line + "\n" for line in checks)
    (folder / "Install-WhaleMate.cmd").write_bytes(script.replace("\n", "\r\n").encode("ascii"))
    print(len(checks), "packages", len(entries), "files")


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
