@echo off
cd /d "%~dp0"

REM Create virtual environment (first run only)
if not exist .venv\Scripts\python.exe python -m venv .venv

REM Activate virtual environment
call .venv\Scripts\activate

REM Install requirements
pip install -r requirements.txt

REM Done
echo Virtual environment created and requirements installed.

python controller.py run
pause
