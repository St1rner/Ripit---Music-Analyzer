import re
import json
import requests
from bs4 import BeautifulSoup
from config import DEFAULT_HEADERS

def fetch_spotify_tracks(spotify_url):
    """Scrapes tracks and artwork for Spotify songs, albums, or playlists via the embed portal."""
    match = re.search(r"(track|album|playlist)[/:]([a-zA-Z0-9]+)", spotify_url)
    if not match:
        raise ValueError("Could not recognize a valid Spotify song, album, or playlist in the link.")

    item_type = match.group(1).lower()
    item_id = match.group(2)
    embed_url = f"https://open.spotify.com/embed/{item_type}/{item_id}"

    response = requests.get(embed_url, headers=DEFAULT_HEADERS)
    if response.status_code != 200:
        raise ValueError(f"Spotify embed unreachable (HTTP {response.status_code})")

    soup = BeautifulSoup(response.text, "html.parser")
    tracks = []

def clean_spotify_cdn_url(url):
    """Ensures Spotify CDN image URLs fetch the highest available resolution (640x640).

    Spotify CDN encodes resolution identifiers in the file hash:
    - 0000b273 = 640x640
    - 00001e02 = 300x300
    - 00004851 = 64x64
    """
    if not url or not isinstance(url, str):
        return None
    url_str = url.strip()
    return url_str.replace("00001e02", "0000b273").replace("00004851", "0000b273")


def extract_best_image_from_payload(payload):
    """Extracts the largest image candidate URL from a Spotify entity, track, or album dictionary.

    Inspects album.get('images'), visualIdentity.get('image'), coverArt.get('sources'),
    and images list.
    """
    if not isinstance(payload, dict):
        return None

    # 1. album.images (standard Spotify Web API track payload or embed)
    album_obj = payload.get("album")
    if isinstance(album_obj, dict):
        album_images = album_obj.get("images", [])
        if isinstance(album_images, list) and album_images:
            sorted_album_images = sorted(
                album_images,
                key=lambda x: (x.get("width") or x.get("height") or 0) if isinstance(x, dict) else 0,
                reverse=True
            )
            if sorted_album_images and isinstance(sorted_album_images[0], dict) and sorted_album_images[0].get("url"):
                return clean_spotify_cdn_url(sorted_album_images[0]["url"])

    # 2. visualIdentity.image
    vis_images = payload.get("visualIdentity", {}).get("image", [])
    if isinstance(vis_images, list) and vis_images:
        sorted_images = sorted(
            vis_images,
            key=lambda x: (x.get("maxWidth") or x.get("maxHeight") or 0) if isinstance(x, dict) else 0,
            reverse=True
        )
        if sorted_images and isinstance(sorted_images[0], dict) and sorted_images[0].get("url"):
            return clean_spotify_cdn_url(sorted_images[0]["url"])

    # 3. coverArt.sources
    cover_sources = payload.get("coverArt", {}).get("sources", [])
    if isinstance(cover_sources, list) and cover_sources:
        sorted_sources = sorted(
            cover_sources,
            key=lambda x: (x.get("width") or x.get("height") or 0) if isinstance(x, dict) else 0,
            reverse=True
        )
        if sorted_sources and isinstance(sorted_sources[0], dict) and sorted_sources[0].get("url"):
            return clean_spotify_cdn_url(sorted_sources[0]["url"])

    # 4. Direct images list
    images = payload.get("images", [])
    if isinstance(images, list) and images:
        sorted_images = sorted(
            images,
            key=lambda x: (x.get("width") or x.get("height") or 0) if isinstance(x, dict) else 0,
            reverse=True
        )
        if sorted_images and isinstance(sorted_images[0], dict) and sorted_images[0].get("url"):
            return clean_spotify_cdn_url(sorted_images[0]["url"])

    return None


# Backward-compatible alias
get_best_image_url = extract_best_image_from_payload


def fetch_spotify_track_artwork(track_id_or_uri):
    """Fetches the unique album/single artwork URL for an individual Spotify track ID or URI.

    Performs a focused secondary call to the Spotify track embed/metadata endpoint,
    inspecting album.get('images'), visualIdentity.get('image'), coverArt, and oEmbed.
    """
    if not track_id_or_uri:
        return None

    if isinstance(track_id_or_uri, dict):
        return extract_best_image_from_payload(track_id_or_uri)

    track_str = str(track_id_or_uri).strip()
    match = re.search(r"track[/:]([a-zA-Z0-9_\-]+)", track_str)
    if match:
        track_id = match.group(1)
    else:
        track_id = track_str.split(":")[-1].split("?")[0].strip()

    if not track_id or not re.match(r"^[a-zA-Z0-9_\-]+$", track_id):
        return None

    # 1. Primary secondary call: Track embed endpoint
    embed_url = f"https://open.spotify.com/embed/track/{track_id}"
    try:
        resp = requests.get(embed_url, headers=DEFAULT_HEADERS, timeout=8)
        if resp.status_code == 200 and resp.text:
            soup = BeautifulSoup(resp.text, "html.parser")
            script = soup.find("script", id="__NEXT_DATA__") or soup.find("script", id="resource")
            if script and script.string:
                data = json.loads(script.string)
                props = data.get("props", {})
                page_props = props.get("pageProps", {})
                state = page_props.get("state", {})
                entity = state.get("data", {}).get("entity") or page_props.get("entity")
                if entity:
                    img_url = extract_best_image_from_payload(entity)
                    if img_url:
                        return img_url
    except Exception:
        pass

    # 2. Secondary fallback: Spotify oEmbed endpoint
    try:
        oembed_url = f"https://open.spotify.com/oembed?url=https://open.spotify.com/track/{track_id}"
        resp_oe = requests.get(oembed_url, headers=DEFAULT_HEADERS, timeout=5)
        if resp_oe.status_code == 200:
            oe_data = resp_oe.json()
            thumb = oe_data.get("thumbnail_url")
            if thumb:
                return clean_spotify_cdn_url(thumb)
    except Exception:
        pass

    return None


def fetch_spotify_tracks(spotify_url):
    """Scrapes tracks and artwork for Spotify songs, albums, or playlists via the embed portal."""
    match = re.search(r"(track|album|playlist)[/:]([a-zA-Z0-9]+)", spotify_url)
    if not match:
        raise ValueError("Could not recognize a valid Spotify song, album, or playlist in the link.")

    item_type = match.group(1).lower()
    item_id = match.group(2)
    embed_url = f"https://open.spotify.com/embed/{item_type}/{item_id}"

    response = requests.get(embed_url, headers=DEFAULT_HEADERS)
    if response.status_code != 200:
        raise ValueError(f"Spotify embed unreachable (HTTP {response.status_code})")

    soup = BeautifulSoup(response.text, "html.parser")
    tracks = []

    entity = None
    resource_script = soup.find("script", id="__NEXT_DATA__") or soup.find("script", id="resource")
    if resource_script and resource_script.string:
        try:
            data = json.loads(resource_script.string)
            props = data.get("props", {})
            page_props = props.get("pageProps", {})
            state = page_props.get("state", {})
            entity = state.get("data", {}).get("entity") or page_props.get("entity")
        except Exception:
            entity = None

    default_image = extract_best_image_from_payload(entity) if entity else None
    if not default_image:
        og_img = soup.find("meta", property="og:image")
        if og_img and og_img.get("content"):
            default_image = clean_spotify_cdn_url(og_img["content"])

    if entity:
        if item_type == "track":
            title = entity.get("title") or entity.get("name")
            artists_list = entity.get("artists", [])
            artist_names = []
            if isinstance(artists_list, list):
                for a in artists_list:
                    if isinstance(a, dict) and a.get("name"):
                        artist_names.append(a["name"])
                    elif isinstance(a, str):
                        artist_names.append(a)
            artist = ", ".join(artist_names) if artist_names else entity.get("subtitle")

            track_img = extract_best_image_from_payload(entity) or default_image
            target_duration = None
            dur_val = entity.get("duration") or entity.get("duration_ms") or entity.get("durationMs")
            if dur_val:
                try:
                    target_duration = int(round(float(dur_val) / 1000.0)) if float(dur_val) > 1000 else int(round(float(dur_val)))
                except (ValueError, TypeError):
                    pass

            if title and artist:
                tracks.append({
                    'title': title,
                    'artist': artist,
                    'forced_artwork_url': track_img,
                    'artwork_url': track_img,
                    'image': track_img,
                    'genre': None,
                    'target_duration': target_duration,
                    'query': f"{artist} - {title}"
                })
        else:
            # album or playlist
            album_artist = entity.get("subtitle") or entity.get("artist")
            track_list = entity.get("trackList", [])
            for item in track_list:
                title = item.get("title") or item.get("name")
                if isinstance(item.get("track"), dict):
                    title = title or item["track"].get("name")

                artist = item.get("subtitle") or (
                    item.get("track", {}).get("artists", [{}])[0].get("name")
                    if isinstance(item.get("track"), dict) else None
                ) or album_artist

                target_duration = None
                dur_val = (
                    item.get("duration")
                    or item.get("duration_ms")
                    or item.get("durationMs")
                    or (item.get("track", {}).get("duration_ms") if isinstance(item.get("track"), dict) else None)
                )
                if dur_val:
                    try:
                        target_duration = int(round(float(dur_val) / 1000.0)) if float(dur_val) > 1000 else int(round(float(dur_val)))
                    except (ValueError, TypeError):
                        pass

                # Deep-Fetch Each Track's Artwork:
                # 1. Check if track payload directly contains album.get('images') or images
                track_obj = item.get("track") if isinstance(item.get("track"), dict) else item
                item_img = extract_best_image_from_payload(track_obj)

                # 2. If not found in payload, perform focused secondary call for the specific track
                if not item_img:
                    track_id = item.get("id") or (item.get("uri") or "").split(":")[-1] or (track_obj.get("id") if isinstance(track_obj, dict) else None)
                    if track_id:
                        item_img = fetch_spotify_track_artwork(track_id)

                # 3. For album URLs, if deep-fetch didn't yield an image, use default_image (the album sleeve).
                # For playlist URLs, DO NOT use the playlist cover (default_image).
                if not item_img and item_type == "album":
                    item_img = default_image

                if title and artist:
                    tracks.append({
                        'title': title,
                        'artist': artist,
                        'forced_artwork_url': item_img,
                        'artwork_url': item_img,
                        'image': item_img,
                        'genre': None,
                        'target_duration': target_duration,
                        'query': f"{artist} - {title}"
                    })

    # HTML Fallbacks if JSON extraction didn't find tracks
    if not tracks:
        if item_type == "track":
            og_title = soup.find("meta", property="og:title")
            og_desc = soup.find("meta", property="og:description")
            title = og_title["content"] if og_title and og_title.get("content") else None
            artist = None
            if og_desc and og_desc.get("content"):
                parts = og_desc["content"].split("·")
                if parts:
                    artist = parts[0].strip()
            if title and artist:
                tracks.append({
                    'title': title,
                    'artist': artist,
                    'forced_artwork_url': default_image,
                    'artwork_url': default_image,
                    'image': default_image,
                    'genre': None,
                    'target_duration': None,
                    'query': f"{artist} - {title}"
                })
        else:
            for row in soup.select('li[data-testid="track-item"], div[class*="TrackItem"]'):
                title_el = row.select_one('[class*="title"], [class*="Name"]')
                artist_el = row.select_one('[class*="artists"], [class*="Subtitle"]')
                if title_el and artist_el:
                    row_link = row.select_one('a[href*="/track/"]')
                    track_img = None
                    if row_link and row_link.get("href"):
                        track_img = fetch_spotify_track_artwork(row_link["href"])
                    if not track_img and item_type == "album":
                        track_img = default_image

                    tracks.append({
                        'title': title_el.get_text(strip=True),
                        'artist': artist_el.get_text(strip=True),
                        'forced_artwork_url': track_img,
                        'artwork_url': track_img,
                        'image': track_img,
                        'genre': None,
                        'target_duration': None,
                        'query': f"{artist_el.get_text(strip=True)} - {title_el.get_text(strip=True)}"
                    })

    if not tracks:
        raise ValueError(f"No tracks could be read from this Spotify {item_type}. Verify the link is public.")

    return item_type, tracks
