#!/usr/bin/env bash
# Builds dist_mac/Ripit.app on macOS (Apple Silicon or Intel).
# Usage:  cd "Music Analysis" && chmod +x packaging/build_mac.sh && packaging/build_mac.sh
set -euo pipefail
cd "$(dirname "$0")"          # runs inside packaging/
APP="../app"                   # the code and its helper tools

if [[ "$(uname)" != "Darwin" ]]; then
  echo "This script must be run on a Mac." >&2; exit 1
fi

case "$(uname -m)" in
  arm64)  FF_ARCH="arm64" ;;
  x86_64) FF_ARCH="amd64" ;;
  *) echo "Unsupported CPU: $(uname -m)" >&2; exit 1 ;;
esac

# --- 1. Python with a working Tk (python.org installer or `brew install python-tk`) ---
PY="${PYTHON:-python3}"
if ! "$PY" -c "import tkinter; tkinter.Tcl()" 2>/dev/null; then
  echo "Your Python ($PY) has no working tkinter." >&2
  echo "Install Python from python.org, or run: brew install python-tk" >&2
  exit 1
fi

# --- 2. Virtual env + dependencies ---
if [[ ! -d .venv-mac ]]; then
  "$PY" -m venv .venv-mac
fi
source .venv-mac/bin/activate
python -m pip install --upgrade pip
python -m pip install -r ../requirements.txt

# --- 3. macOS helper binaries (ffmpeg, ffprobe, yt-dlp) into app/bin_mac/ ---
mkdir -p $APP/bin_mac
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if [[ ! -x $APP/bin_mac/ffmpeg || ! -x $APP/bin_mac/ffprobe ]]; then
  echo "Downloading static ffmpeg/ffprobe for macOS $FF_ARCH..."
  for tool in ffmpeg ffprobe; do
    curl -fL "https://ffmpeg.martin-riedl.de/redirect/latest/macos/${FF_ARCH}/release/${tool}.zip" -o "$TMP/${tool}.zip"
    unzip -o -q "$TMP/${tool}.zip" -d "$TMP/${tool}"
    find "$TMP/${tool}" -type f -name "$tool" -exec cp {} "$APP/bin_mac/$tool" \;
  done
fi

if [[ ! -x $APP/bin_mac/yt-dlp ]]; then
  echo "Downloading yt-dlp for macOS..."
  curl -fL "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_macos" -o $APP/bin_mac/yt-dlp
fi

chmod +x $APP/bin_mac/ffmpeg $APP/bin_mac/ffprobe $APP/bin_mac/yt-dlp
xattr -dr com.apple.quarantine $APP/bin_mac 2>/dev/null || true
$APP/bin_mac/ffmpeg -hide_banner -version | sed -n 1p
$APP/bin_mac/yt-dlp --version

# --- 4. Build the .app ---
# Separate output folders so the Windows build in dist/ is never touched
rm -rf build_mac dist_mac
pyinstaller --noconfirm --distpath dist_mac --workpath build_mac Ripit.spec

# Ad-hoc sign so Apple Silicon will launch it (not notarized: first launch needs right-click > Open)
codesign --force --deep --sign - dist_mac/Ripit.app

echo
echo "Done: $(pwd)/dist_mac/Ripit.app"
echo "Drag it into /Applications. First launch: right-click > Open (or System Settings > Privacy & Security > Open Anyway)."
