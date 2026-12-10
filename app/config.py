import os

# --- Default Paths ---
DEFAULT_MUSIC_DIR = os.path.join(os.path.expanduser("~"), "Music", "Bootlegs")

# --- HTTP Request Settings ---
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9"
}

# --- Audio & Duration Constraints ---
MIN_DURATION_EXTENDED = 200   # 3m 20s cutoff for extended mixes
MIN_DURATION_STANDARD = 90    # 1m 30s cutoff for standard tracks
MAX_DURATION_SEARCH = 660     # 11 minutes maximum cutoff (rejects full sets/mixes)
DURATION_TOLERANCE_SECONDS = 8  # +/- 8s matching window for cross-examination

# --- Artwork Settings ---
MAX_ARTWORK_DIMENSION = 800   # 800x800 CDJ & Rekordbox friendly cap
JPEG_QUALITY = 92

# --- Scraper Recommendation Filter Keywords ---
EXCLUDE_KEYWORDS = {
    "recommendation", "recommendations", "similar", "carousel",
    "top", "bought", "related", "chart", "popular", "people-also-bought"
}

# --- Theme Palettes ---
# Ripit uses the Sun Valley (sv_ttk) theme - the Windows 11 look - in its dark
# and light flavours. These colours match it, for the parts Ripit draws itself
# (logo, progress bar, log, highlights). "mode" picks the sv_ttk flavour.
THEMES = {
    "Dark Mode": {
        "display_name": "Dark Mode",
        "bg_canvas": "#1C1C1C",
        "bg_surface": "#2B2B2B",
        "accent": "#57C8FF",
        "hover": "#7FD4FF",
        "text_main": "#D6D6D6",
        "text_bright": "#FAFAFA",
        "text_muted": "#A0A0A0",
        "mode": "dark",
    },
    "Light Mode": {
        "display_name": "Light Mode",
        "bg_canvas": "#FAFAFA",
        "bg_surface": "#EDEDED",
        "accent": "#005FB8",
        "hover": "#1A73C8",
        "text_main": "#333333",
        "text_bright": "#1C1C1C",
        "text_muted": "#5F5F5F",
        "mode": "light",
    },
}
THEME_CHOICES = ["Dark Mode", "Light Mode"]

# Older theme names (from earlier versions) map onto the new ones
for _old in ("Dark", "Dark (Mocha)", "Espresso", "Espresso (Java)", "Espresso (Gruvbox)",
             "Storm", "Storm (Tokyo Night)", "Velvet", "Velvet (Catppuccin)", "Rekordbox Dark"):
    THEMES[_old] = THEMES["Dark Mode"]
for _old in ("Light", "Light (Latte)"):
    THEMES[_old] = THEMES["Light Mode"]
