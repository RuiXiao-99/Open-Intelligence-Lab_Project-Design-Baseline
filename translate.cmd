@echo off
cd /d "%~dp0"
py -3 -m uv --version >nul 2>&1
if errorlevel 1 py -3 -m pip install --user uv
py -3 -m uv run --no-project --python 3.12 --with argostranslate research.py translate --limit 20 --open
pause
