#!/usr/bin/env bash
# ============================================================
# install_service.sh — One-command systemd installer for PiSpace
# ============================================================
# Installs the bundled `pispace.service` file into systemd,
# reloads the unit definitions, enables PiSpace on boot, and
# starts the service immediately.
#
# Usage:
#   sudo ./install_service.sh
#
# Optional:
#   sudo ./install_service.sh --restart-only
#       Re-copy the unit and restart the service without changing
#       enable/disable state.
# ============================================================
set -euo pipefail

PROJECT_DIR="/home/kaipi/pispace/start"
SERVICE_SRC="$PROJECT_DIR/pispace.service"
SERVICE_DST="/etc/systemd/system/pispace.service"
MODE="install"

if [[ "${1:-}" == "--restart-only" ]]; then
  MODE="restart-only"
fi

if [[ $EUID -ne 0 ]]; then
  echo "Please run with sudo: sudo $0 ${1:-}" >&2
  exit 1
fi

if [[ ! -f "$SERVICE_SRC" ]]; then
  echo "Service file not found: $SERVICE_SRC" >&2
  exit 1
fi

cp "$SERVICE_SRC" "$SERVICE_DST"
systemctl daemon-reload

if [[ "$MODE" == "install" ]]; then
  systemctl enable --now pispace.service
else
  systemctl restart pispace.service
fi

echo
echo "PiSpace service is installed."
echo "Status:  systemctl status pispace.service"
echo "Logs:    journalctl -u pispace.service -f"
