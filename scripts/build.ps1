$ErrorActionPreference="Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$python = if ($env:WHALEMATE_BUILD_PYTHON) { $env:WHALEMATE_BUILD_PYTHON } else { ".\.venv\Scripts\python.exe" }
$program = & $python app/version.py
if ($LASTEXITCODE -or $program -notmatch '^WhaleMateV[0-9]+$') { throw "Version error" }
& $python -m PyInstaller --noconfirm --windowed --onedir --name $program --add-data 'scripts/ocr.ps1;scripts' --add-data 'scripts/infer.py;scripts' --add-data 'scripts/wm_lora.py;scripts' --add-data 'scripts/voice.ps1;scripts' --icon assets/whale.ico --add-data 'assets;assets' --add-data 'config;config' --add-data 'ui/theme.qss;ui' --collect-submodules win32ctypes.core.ctypes --exclude-module pytest --exclude-module docx --exclude-module PySide6.QtTest --exclude-module tkinter main.py
if ($LASTEXITCODE) { throw "Packaging failed" }
& $python scripts/licenses.py
if ($LASTEXITCODE) { throw "Notices failed" }
Copy-Item -Path "docs/21*.md" -Destination dist/$program
Copy-Item -LiteralPath 'README.md' -Destination dist/$program
Copy-Item -Path 'docs/08_*.md' -Destination dist/$program
Set-Content -LiteralPath "dist/$program/Classroom.cmd" -Value ('@start "" "%~dp0'+$program+'.exe" --demo') -Encoding ascii

Copy-Item -Path "docs/23*.md" -Destination dist/$program

Copy-Item -LiteralPath "scripts/Check-Audio.cmd" -Destination dist/$program
