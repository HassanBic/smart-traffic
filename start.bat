@echo off
rem One-step start for Windows: double-click this file.
cd /d "%~dp0backend"
if not exist .venv (
  echo First run: creating a Python environment and installing packages. This takes a few minutes...
  python -m venv .venv || goto :error
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\pip install -r requirements.txt || goto :error
  .venv\Scripts\pip install "git+https://github.com/ultralytics/CLIP.git" || echo Skipped optional zero-shot helmet/plate support.
)
.venv\Scripts\python run.py
goto :eof
:error
echo.
echo Setup failed. Check that Python 3.10 or newer is installed and on PATH.
pause
