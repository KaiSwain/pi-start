#!/usr/bin/env bash
# ============================================================
# run_pispace.sh — Stable launcher for systemd / detached runs
# ============================================================
# Starts PiSpace from the project virtual environment.
#
# Why this script exists:
#   - systemd wants one stable command to execute
#   - we want the correct working directory every time
#   - we want unbuffered Python logs in `journalctl`
#
# Usage:
#   ./run_pispace.sh
# ============================================================
set -euo pipefail

PROJECT_DIR="/home/kaipi/pispace/start"
VENV_DIR="$PROJECT_DIR/venv"
PYTHON_BIN="$VENV_DIR/bin/python"

cd "$PROJECT_DIR"
export PYTHONUNBUFFERED=1

exec "$PYTHON_BIN" main.py
