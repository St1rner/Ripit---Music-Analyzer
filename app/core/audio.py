import os
import sys
import shutil
import subprocess

__all__ = [
    "get_resource_path",
    "get_ffmpeg_path",
    "get_ffprobe_path",
    "get_ytdlp_path",
    "execute_ytdlp",
    "convert_to_aiff",
    "no_window_kwargs",
    "IS_WINDOWS",
    "IS_MAC",
    "IS_LINUX",
    "BIN_DIR",
]


IS_WINDOWS = os.name == "nt"
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

# Bundled helper binaries live in a per-OS folder so each build only ships its own:
#   Windows -> bin/        (ffmpeg.exe, ffprobe.exe, yt-dlp.exe)
#   macOS   -> bin_mac/    (ffmpeg, ffprobe, yt-dlp)
#   Linux   -> bin_linux/  (ffmpeg, ffprobe, yt-dlp)
# If the folder is missing, the system-installed tools on PATH are used instead.
if IS_WINDOWS:
    BIN_DIR = "bin"
elif IS_MAC:
    BIN_DIR = "bin_mac"
else:
    BIN_DIR = "bin_linux"

# Apps launched from Finder or a Linux app menu may not inherit the shell PATH,
# so common install folders are searched as well.
if IS_MAC:
    _EXTRA_SEARCH_DIRS = ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"]
elif IS_LINUX:
    _EXTRA_SEARCH_DIRS = [
        os.path.expanduser("~/.local/bin"), "/usr/local/bin", "/usr/bin",
        "/snap/bin", "/var/lib/flatpak/exports/bin",
    ]
else:
    _EXTRA_SEARCH_DIRS = []

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_resource_path(relative_path: str) -> str:
    """Resolves path for development and PyInstaller frozen runtime."""
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        base = sys._MEIPASS
    else:
        base = _PROJECT_ROOT
    return os.path.join(base, relative_path)


def _bundled_bin(name: str) -> str:
    """Path to a bundled helper binary for the current OS (may not exist)."""
    filename = f"{name}.exe" if IS_WINDOWS else name
    return get_resource_path(os.path.join(BIN_DIR, filename))


def _find_binary(name: str) -> str | None:
    """Bundled binary first, then system PATH, then common install folders."""
    local_bin = _bundled_bin(name)
    if os.path.exists(local_bin):
        if not IS_WINDOWS and not os.access(local_bin, os.X_OK):
            try:
                os.chmod(local_bin, 0o755)
            except OSError:
                pass
        return local_bin
    which_bin = shutil.which(name)
    if which_bin:
        return which_bin
    if _EXTRA_SEARCH_DIRS:
        which_bin = shutil.which(name, path=os.pathsep.join(_EXTRA_SEARCH_DIRS))
        if which_bin:
            return which_bin
    return None


def no_window_kwargs() -> dict:
    """Extra subprocess kwargs that hide console windows on Windows (no-op elsewhere)."""
    if IS_WINDOWS:
        return {'creationflags': subprocess.CREATE_NO_WINDOW}
    return {}


def get_ffmpeg_path() -> str:
    """Returns the ffmpeg binary for this OS, falling back to 'ffmpeg'."""
    return _find_binary("ffmpeg") or "ffmpeg"


def get_ffprobe_path() -> str:
    """Returns the ffprobe binary for this OS, falling back to 'ffprobe'."""
    return _find_binary("ffprobe") or "ffprobe"


def get_ytdlp_path() -> str | None:
    """Locates the yt-dlp binary for this OS (bundled, then PATH), or None."""
    return _find_binary("yt-dlp")


def execute_ytdlp(args, check=False, capture_output=True, timeout=None):
    """Executes yt-dlp binary (console window hidden on Windows).
    
    Prefers the bundled binary for this OS, falling back to system PATH 'yt-dlp'.
    Raises FileNotFoundError if no binary is found.
    """
    bin_path = get_ytdlp_path()
    if not bin_path:
        raise FileNotFoundError("yt-dlp binary could not be found.")
    cmd = [bin_path] + list(args)
    extra_kwargs = no_window_kwargs()
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE if capture_output else subprocess.DEVNULL,
        stderr=subprocess.PIPE if capture_output else subprocess.DEVNULL,
        text=True,
        check=check,
        timeout=timeout,
        **extra_kwargs
    )


def convert_to_aiff(input_wav, output_aiff, normalize=False, log_callback=None):
    """Transcodes an uncompressed WAV file to AIFF with an ID3v2.4 container via FFmpeg.
    
    If normalize=True, injects the single-pass EBU R128 loudnorm filter (True Peak -1.0 dB ceiling).
    """
    ffmpeg_bin = get_ffmpeg_path()
    if normalize:
        if log_callback:
            log_callback("[*] Applying EBU R128 True Peak normalization (-1.0 dB ceiling)...")
        cmd = [
            ffmpeg_bin, '-y', '-i', input_wav,
            '-af', 'loudnorm=I=-14:TP=-1.0:LRA=11:print_format=summary',
            '-write_id3v2', '1',
            '-id3v2_version', '4',
            '-c:a', 'pcm_s16be',
            output_aiff
        ]
    else:
        cmd = [
            ffmpeg_bin, '-y', '-i', input_wav,
            '-write_id3v2', '1',
            '-id3v2_version', '4',
            '-c:a', 'pcm_s16be',
            output_aiff
        ]
    extra_kwargs = no_window_kwargs()
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, **extra_kwargs)
    if os.path.exists(input_wav):
        os.remove(input_wav)
