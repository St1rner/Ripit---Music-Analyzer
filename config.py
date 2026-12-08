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
# Ripit's look is "Mocha": dark-roast browns with a latte-cream accent.
# Light mode ("Latte") is the same family flipped. The theme menu offers
# System (follows the computer's dark/light setting), Dark and Light.
THEMES = {
    "Dark": {
        "display_name": "Dark (Mocha)",
        "bg_canvas": "#241A15",
        "bg_surface": "#33261F",
        "accent": "#D8B48C",
        "hover": "#EACCA6",
        "text_main": "#E3D2BF",
        "text_bright": "#F4EADC",
        "text_muted": "#A88F7B",
        "mode": "dark",
    },
    "Light": {
        "display_name": "Light (Latte)",
        "bg_canvas": "#F7F0E6",
        "bg_surface": "#ECE1D3",
        "accent": "#6F4A2E",
        "hover": "#8A5E3D",
        "text_main": "#4A3428",
        "text_bright": "#2B1D16",
        "text_muted": "#6E5646",
        "mode": "light",
    },
}
THEME_CHOICES = ["System", "Dark", "Light"]
DEFAULT_THEME_CHOICE = "System"

# Older theme names (from earlier versions) map onto the new ones
for _old in ("Espresso", "Espresso (Java)", "Espresso (Gruvbox)", "Storm", "Storm (Tokyo Night)",
             "Velvet", "Velvet (Catppuccin)", "Rekordbox Dark", "Dark (Mocha)"):
    THEMES[_old] = THEMES["Dark"]
THEMES["Light (Latte)"] = THEMES["Light"]
