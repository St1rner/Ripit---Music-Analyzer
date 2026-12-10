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
# Two neutral themes. On first launch Ripit picks the one matching the
# computer's own dark/light setting; the Theme menu switches between them.
THEMES = {
    "Dark Mode": {
        "display_name": "Dark Mode",
        "bg_canvas": "#1C1C1E",
        "bg_surface": "#2A2A2D",
        "accent": "#E8E8EA",
        "hover": "#FFFFFF",
        "text_main": "#D4D4D8",
        "text_bright": "#F4F4F5",
        "text_muted": "#9E9EA6",
        "mode": "dark",
    },
    "Light Mode": {
        "display_name": "Light Mode",
        "bg_canvas": "#FAFAFA",
        "bg_surface": "#EDEDEF",
        "accent": "#1F1F23",
        "hover": "#3A3A40",
        "text_main": "#3F3F46",
        "text_bright": "#18181B",
        "text_muted": "#64646C",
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
