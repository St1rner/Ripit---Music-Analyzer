#!/usr/bin/env bash
# Builds dist_linux/Ripit/Ripit on Linux (x86_64 or arm64).
# Usage:  cd "Music Analysis" && chmod +x packaging/build_linux.sh && packaging/build_linux.sh
#         ./build_linux.sh install   # also adds Ripit to your app menu
#
# Before the first build (Ubuntu / Pop!_OS / Debian):
#   sudo apt install python3-venv python3-tk curl xz-utils
set -euo pipefail
cd "$(dirname "$0")"          # runs inside packaging/
APP="../app"                   # the code and its helper tools

if [[ "$(uname)" != "Linux" ]]; then
  echo "This script must be run on Linux." >&2; exit 1
fi

case "$(uname -m)" in
  x86_64)        FF_ARCH="linux64";      YT_NAME="yt-dlp_linux" ;;
  aarch64|arm64) FF_ARCH="linuxarm64";   YT_NAME="yt-dlp_linux_aarch64" ;;
  *) echo "Unsupported CPU: $(uname -m)" >&2; exit 1 ;;
esac

# --- 1. Python with a working Tk ---
PY="${PYTHON:-python3}"
if ! "$PY" -c "import tkinter; tkinter.Tcl()" 2>/dev/null; then
  echo "Your Python ($PY) has no working tkinter." >&2
  echo "Run: sudo apt install python3-tk   (Fedora: sudo dnf install python3-tkinter)" >&2
  exit 1
fi

# --- 2. Virtual env + dependencies ---
if [[ ! -d .venv-linux ]]; then
  "$PY" -m venv .venv-linux
fi
source .venv-linux/bin/activate
python -m pip install --upgrade pip
python -m pip install -r ../requirements.txt

# --- 3. Linux helper binaries (ffmpeg, ffprobe, yt-dlp) into app/bin_linux/ ---
mkdir -p $APP/bin_linux
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if [[ ! -x $APP/bin_linux/ffmpeg || ! -x $APP/bin_linux/ffprobe ]]; then
  echo "Downloading static ffmpeg/ffprobe for Linux ($FF_ARCH)..."
  curl -fL "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-${FF_ARCH}-gpl.tar.xz" -o "$TMP/ffmpeg.tar.xz"
  tar -xJf "$TMP/ffmpeg.tar.xz" -C "$TMP"
  cp "$TMP"/ffmpeg-*/bin/ffmpeg "$TMP"/ffmpeg-*/bin/ffprobe $APP/bin_linux/
fi

if [[ ! -x $APP/bin_linux/yt-dlp ]]; then
  echo "Downloading yt-dlp for Linux..."
  curl -fL "https://github.com/yt-dlp/yt-dlp/releases/latest/download/${YT_NAME}" -o $APP/bin_linux/yt-dlp
fi

chmod +x $APP/bin_linux/ffmpeg $APP/bin_linux/ffprobe $APP/bin_linux/yt-dlp
$APP/bin_linux/ffmpeg -hide_banner -version | sed -n 1p
$APP/bin_linux/yt-dlp --version

# --- 4. Build the app ---
# Separate output folders so the Windows (dist/) and Mac (dist_mac/) builds are never touched
rm -rf build_linux dist_linux
pyinstaller --noconfirm --distpath dist_linux --workpath build_linux Ripit.spec

# --- 5. Quick self-test of the built app ---
RIPIT_SELFTEST="$TMP/selftest.txt" dist_linux/Ripit/Ripit || true
cat "$TMP/selftest.txt"

echo
echo "Done: $(pwd)/dist_linux/Ripit/Ripit"

# --- 6. Optional: install into ~/.local and add an app-menu entry ---
if [[ "${1:-}" == "install" ]]; then
  DEST="$HOME/.local/opt/Ripit"
  rm -rf "$DEST" && mkdir -p "$(dirname "$DEST")" "$HOME/.local/bin" "$HOME/.local/share/applications"
  cp -r dist_linux/Ripit "$DEST"
  ln -sf "$DEST/Ripit" "$HOME/.local/bin/ripit"
  mkdir -p "$HOME/.local/share/icons/hicolor/512x512/apps"
  cp "$APP/assets/ripit.png" "$HOME/.local/share/icons/hicolor/512x512/apps/ripit.png"
  cat > "$HOME/.local/share/applications/ripit.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Ripit
Comment=AIFF audio ripper and Rekordbox metadata tagger
Exec=$DEST/Ripit
Icon=ripit
Terminal=false
Categories=AudioVideo;Audio;
EOF
  echo "Installed. Open Ripit from your app menu, or type 'ripit' in a terminal."
fi
