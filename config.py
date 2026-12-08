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
THEMES = {
    "Storm": {
        "display_name": "Storm (Tokyo Night)",
        "bg_canvas": "#24283B",
        "bg_surface": "#1F2335",
        "accent": "#E0AF68",
        "hover": "#FF9E64",
        "text_main": "#C0CAF5",
        "text_bright": "#D5DDFF",
        "text_muted": "#565F89"
    },
    "Velvet": {
        "display_name": "Velvet (Catppuccin)",
        "bg_canvas": "#24273A",
        "bg_surface": "#1E2030",
        "accent": "#EED49F",
        "hover": "#F5A97F",
        "text_main": "#CAD3F5",
        "text_bright": "#F4DBD6",
        "text_muted": "#5B6078"
    },
    "Espresso": {
        "display_name": "Espresso (Gruvbox)",
        "bg_canvas": "#282828",
        "bg_surface": "#32302F",
        "accent": "#FABD2F",
        "hover": "#FE8019",
        "text_main": "#D5C4A1",
        "text_bright": "#EBDBB2",
        "text_muted": "#665C54"
    }
}
THEMES["Storm (Tokyo Night)"] = THEMES["Storm"]
THEMES["Velvet (Catppuccin)"] = THEMES["Velvet"]
THEMES["Espresso (Gruvbox)"] = THEMES["Espresso"]
