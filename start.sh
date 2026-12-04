#!/usr/bin/env bash
# One-step start for macOS / Linux:  ./start.sh
set -e
cd "$(dirname "$0")/backend"
if [ ! -d .venv ]; then
  echo "First run: creating a Python environment and installing packages (this takes a few minutes)..."
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
  .venv/bin/pip install "git+https://github.com/ultralytics/CLIP.git" || echo "Skipped optional zero-shot helmet/plate support."
fi
.venv/bin/python run.py
