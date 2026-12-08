"""ripit - AIFF Audio Ripper & Rekordbox Metadata Enrichment.

Legacy entry point (delegates to modular run.py). This is the file the builds
package, so it works the same on Windows, macOS and Linux.
"""
from gui import RipitApp
from run import main
from core.pipeline import rip_single_track, process_pipeline, process_input, parse_artist_title_from_string, sanitize_track_title
from core.audio import convert_to_aiff
from scrapers.beatport import scrape_beatport
from scrapers.apple import fetch_apple_music_tracks
from scrapers.spotify import fetch_spotify_tracks, fetch_spotify_track_artwork

__all__ = [
    "RipitApp",
    "main",
    "rip_single_track",
    "process_pipeline",
    "process_input",
    "parse_artist_title_from_string",
    "sanitize_track_title",
    "convert_to_aiff",
    "scrape_beatport",
    "fetch_apple_music_tracks",
    "fetch_spotify_tracks",
    "fetch_spotify_track_artwork",
]

if __name__ == "__main__":
    main()