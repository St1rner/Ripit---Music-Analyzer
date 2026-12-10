# Ripit

**Version 2.0.0**

Rips audio from YouTube, SoundCloud, Beatport, Apple Music and Spotify links to
AIFF, with full Rekordbox-ready tags and artwork. Runs on **Windows, macOS and Linux**.

## Run it

- **Just want the app?** Download it from **Releases** (newest **Ripit x.y.z**):

  | System | File | How to open |
  |---|---|---|
  | Windows | `Ripit-<version>-Windows.zip` | Unzip, run `Ripit\Ripit.exe` |
  | Mac (Apple chip) | `Ripit-<version>-Mac.zip` | Double-click to unzip. First launch: right-click **Ripit → Open** |
  | Linux (x86_64) | `Ripit-<version>-Linux.tar.gz` | `tar -xzf Ripit-*-Linux.tar.gz && ./Ripit/Ripit` |

- **Have Python?** Double-click **`Ripit.pyw`** in this folder (Mac/Linux:
  `python3 Ripit.pyw`). Setup is below.

## What's in this folder

| | |
|---|---|
| `Ripit.pyw` | Double-click to run Ripit |
| `app/` | All of Ripit's code, icons and helper tools |
| `packaging/` | Build settings and scripts for the Windows, Mac and Linux apps |
| `requirements.txt` | Python packages Ripit needs |

## Run from source

Needs Python 3.10+ with tkinter, plus ffmpeg and yt-dlp (bundled in the builds;
for source runs, put them in `app/bin/` on Windows or install them system-wide).

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python Ripit.pyw
```

Linux prerequisites (Ubuntu / Pop!_OS / Debian):
```bash
sudo apt install python3-venv python3-tk ffmpeg
```

## Build it yourself

PyInstaller can't cross-compile, so each app is built on its own system:

| System | Command | Output | Bundled tools folder |
|---|---|---|---|
| Windows | `pyinstaller packaging/Ripit.spec` | `dist/Ripit/Ripit.exe` | `app/bin/` |
| macOS | `packaging/build_mac.sh` | `packaging/dist_mac/Ripit.app` | `app/bin_mac/` (downloaded by the script) |
| Linux | `packaging/build_linux.sh` | `packaging/dist_linux/Ripit/Ripit` | `app/bin_linux/` (downloaded by the script) |

On Linux, `packaging/build_linux.sh install` also adds Ripit to your app menu and a
`ripit` command to your terminal.

The logo (an evil saw blade) is drawn in code by `app/icon.py`. If you change it,
run `python app/icon.py` to refresh the app icons in `app/assets/` before building.

The tools folders (`app/bin*/`) aren't in the repo: ffmpeg is over GitHub's 100 MB
file limit. The build scripts and the GitHub workflow download them per OS.

## Options

Click **Options** (next to Rip Audio) for the extras: prefer extended / club
mixes, save album art, normalize loudness, and update the download engine
(yt-dlp). When any extra is on, the button says so, e.g. **Options · 2 on**.

## Using the library panel

The bottom half of the window is one tree of your folders and tracks:

- **Click a folder** to save rips there. It turns bold and says **Saving here**.
- **Double-click a folder** (or its arrow) to open it: its tracks are listed
  underneath, newest first. Home, other drives and USB sticks are at the top level.
- **New rips appear on their own** and glow until you close Ripit.
- **Collapse all** folds everything back up.
- **Progress bar:** shows what Ripit is doing right now. Click it to swap the
  library for the full log; click again to go back.

## Themes

Ripit uses **Sun Valley** ([sv-ttk](https://github.com/rdbende/Sun-Valley-ttk-theme)),
the Windows 11 look, in **Dark Mode** and **Light Mode** (Theme menu). It starts in
whichever one your computer uses. The Rip Audio button is green in both.

## Tips

- **Blurry or tiny window on a high-res Linux screen?** Set the scale yourself:
  `RIPIT_SCALE=2 ./Ripit/Ripit` (or 1.5, 1.25 ...).
- **Health check:** `RIPIT_SELFTEST=check.txt ./Ripit/Ripit` writes a report
  confirming ffmpeg, ffprobe and yt-dlp are found and working.
- Default save folder is `~/Music/Bootlegs` on every system (change it with **Browse**).

## Versions

The version lives in one place, `app/version.py`. Change it there before pushing a
release: `2.0.1` for a small fix, `2.1.0` for a new feature, `3.0.0` for a big
change. Each push to `main` builds the apps and publishes them as
**Ripit <version>** on the Releases page. Pushing again without changing the
number replaces that release with fresh builds. The version also shows in the
app's Options drawer.

