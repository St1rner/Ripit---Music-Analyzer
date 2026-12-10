"""ripit - AIFF Audio Ripper & Rekordbox Metadata Enrichment.

Root execution entry point.

Set RIPIT_SELFTEST=<path to a text file> to run a quick check instead of opening
the window: it confirms the app's code loads and that ffmpeg, ffprobe and yt-dlp
are found and run. The automated builds use this to test each app before release.
"""
import os
import platform
import subprocess
import sys


def _selftest(report_path):
    from core.audio import (
        BIN_DIR, get_ffmpeg_path, get_ffprobe_path, get_ytdlp_path, no_window_kwargs,
    )
    import gui  # noqa: F401  (confirms the whole app imports)
    import scrapers  # noqa: F401
    import explorer  # noqa: F401
    import icon
    icon.app_icon(64), icon.header_images(60)   # logo drawing works
    from PIL import Image, ImageDraw  # noqa: F401  (icons + header logo)
    import sv_ttk
    theme_dir = os.path.join(os.path.dirname(sv_ttk.__file__), "theme")
    if not os.path.isfile(os.path.join(theme_dir, "dark.tcl")):
        raise FileNotFoundError("Sun Valley theme files are missing from the build")

    from version import __version__
    lines = [f"Ripit {__version__} self-test on {platform.system()} {platform.machine()}",
             f"Bundled tools folder: {BIN_DIR}"]
    ok = True
    for name, path, flag in (
        ("ffmpeg", get_ffmpeg_path(), "-version"),
        ("ffprobe", get_ffprobe_path(), "-version"),
        ("yt-dlp", get_ytdlp_path(), "--version"),
    ):
        try:
            proc = subprocess.run([path, flag], capture_output=True, text=True,
                                  timeout=60, **no_window_kwargs())
            first = (proc.stdout or proc.stderr).strip().splitlines()[0]
            lines.append(f"[ok]   {name}: {path} -> {first}")
            ok = ok and proc.returncode == 0
        except Exception as err:  # missing or broken binary
            lines.append(f"[FAIL] {name}: {path} -> {err}")
            ok = False
    lines.append("PASSED" if ok else "FAILED")
    with open(report_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return 0 if ok else 1


def main():
    report = os.environ.get("RIPIT_SELFTEST")
    if report:
        sys.exit(_selftest(report))

    from gui import RipitApp
    app = RipitApp()
    app.mainloop()


if __name__ == "__main__":
    main()
