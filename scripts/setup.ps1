param([string]$Python = "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
if (!(Test-Path -LiteralPath $Python)) { $Python = "python" }
& $Python -m venv .venv
if ($LASTEXITCODE) { throw "Python 3.11 is required" }
& .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
if ($LASTEXITCODE) { throw "Dependency installation failed" }
