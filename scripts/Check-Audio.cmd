@echo off
start "" /wait "%~dp0WhaleMateV231.exe" --offline-check
echo Test exit code: %errorlevel%
if exist "%TEMP%\WhaleMate231-test.txt" notepad "%TEMP%\WhaleMate231-test.txt"
pause
