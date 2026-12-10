"""Scraper modules for Apple Music, Spotify, and Beatport."""
from .apple import fetch_apple_music_tracks
from .spotify import fetch_spotify_tracks, fetch_spotify_track_artwork
from .beatport import scrape_beatport

__all__ = [
    "fetch_apple_music_tracks",
    "fetch_spotify_tracks",
    "fetch_spotify_track_artwork",
    "scrape_beatport",
]
