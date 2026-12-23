@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m scripts.reset_data --yes
) else (
    python -m scripts.reset_data --yes
)
endlocal
