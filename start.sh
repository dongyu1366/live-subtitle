#!/usr/bin/env bash
# One-shot launcher: translation pipeline + floating subtitle overlay (Windows).
# Usage: ./start.sh <YouTube live/video URL>
set -euo pipefail
cd "$(dirname "$0")"
URL="${1:?usage: ./start.sh <YouTube URL>}"
export PATH="$HOME/.local/bin:$PATH"

cleanup() {
  trap - EXIT INT TERM
  powershell.exe -NoProfile -Command 'Stop-Process -Name overlay -Force -ErrorAction SilentlyContinue' >/dev/null 2>&1 || true
  echo "stopped."
}
trap cleanup EXIT INT TERM

# overlay.exe is built once with: powershell.exe -File overlay/build.ps1
if ! powershell.exe -NoProfile -Command 'if (Test-Path "$env:LOCALAPPDATA\LiveSubtitle\overlay.exe") {exit 0} else {exit 1}'; then
  echo "overlay.exe not found, building..."
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(wslpath -w overlay/build.ps1)"
fi
powershell.exe -NoProfile -Command 'Stop-Process -Name overlay -Force -ErrorAction SilentlyContinue' >/dev/null 2>&1 || true
powershell.exe -NoProfile -Command 'Start-Process "$env:LOCALAPPDATA\LiveSubtitle\overlay.exe"'
echo "overlay started (tray icon: double-click to unlock/move)"

uv run python src/live.py "$URL"
