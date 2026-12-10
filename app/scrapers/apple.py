import json
import requests
from bs4 import BeautifulSoup
from config import DEFAULT_HEADERS

def fetch_apple_music_tracks(url):
    """Scrapes tracks and cover art from Apple Music's modern layout."""
    clean_url = url.split("?")[0]
    response = requests.get(clean_url, headers=DEFAULT_HEADERS)
    if response.status_code != 200:
        raise ValueError(f"Could not load Apple Music page (Status: {response.status_code})")

    soup = BeautifulSoup(response.text, "html.parser")
    server_data_tag = soup.find("script", id="serialized-server-data")
    if not server_data_tag or not server_data_tag.string:
        raise ValueError("Could not find server data block in Apple Music page.")

    try:
        data = json.loads(server_data_tag.string)
    except Exception as e:
        raise ValueError(f"Failed to decode server JSON: {e}")

    tracks = []
    seen_queries = set()

    def scan_for_tracks(node):
        if isinstance(node, dict):
            if "artistName" in node and isinstance(node["artistName"], str):
                artist = node["artistName"].strip()
                title = node.get("title") or node.get("name")
                if isinstance(title, dict):
                    title = title.get("string") or title.get("text")
                
                if title and isinstance(title, str) and artist:
                    title = title.strip()
                    query = f"{artist} - {title}"
                    
                    # Extract Primary Genre
                    genre = None
                    if "genreNames" in node and isinstance(node["genreNames"], list) and node["genreNames"]:
                        genre = str(node["genreNames"][0]).strip()
                    elif "primaryGenreName" in node and isinstance(node["primaryGenreName"], str) and node["primaryGenreName"].strip():
                        genre = node["primaryGenreName"].strip()
                    elif "genres" in node and isinstance(node["genres"], list) and node["genres"]:
                        first_g = node["genres"][0]
                        if isinstance(first_g, dict) and first_g.get("name"):
                            genre = str(first_g["name"]).strip()
                        elif isinstance(first_g, str):
                            genre = first_g.strip()

                    # Extract Target Duration (seconds)
                    target_duration = None
                    if "durationInMillis" in node and node["durationInMillis"]:
                        try:
                            target_duration = int(round(float(node["durationInMillis"]) / 1000.0))
                        except (ValueError, TypeError):
                            pass
                    elif "duration" in node and node["duration"]:
                        try:
                            target_duration = int(round(float(node["duration"])))
                        except (ValueError, TypeError):
                            pass

                    # Extract Artwork URL
                    artwork_data = node.get("artwork", {})
                    image_url = None
                    if isinstance(artwork_data, dict):
                        raw_art = artwork_data.get("url")
                        if raw_art:
                            formatted_art = raw_art.replace("{f}", "jpg").replace("{w}", "800").replace("{h}", "800")
                            if not formatted_art.endswith((".jpg", ".jpeg", ".png", ".webp")):
                                formatted_art += ".jpg"
                            image_url = formatted_art

                    if query not in seen_queries:
                        seen_queries.add(query)
                        tracks.append({
                            'title': title,
                            'artist': artist,
                            'artwork_url': image_url,
                            'image': image_url,
                            'genre': genre,
                            'target_duration': target_duration,
                            'query': query
                        })

            for v in node.values():
                scan_for_tracks(v)

        elif isinstance(node, list):
            for item in node:
                scan_for_tracks(item)

    scan_for_tracks(data)

    if not tracks:
        raise ValueError("Found server data block, but no tracks could be extracted.")

    return tracks
