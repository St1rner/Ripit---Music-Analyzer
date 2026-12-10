import re
import json
import requests
from bs4 import BeautifulSoup
from config import DEFAULT_HEADERS

def format_beatport_image_url(raw_url):
    """Formats a Beatport dynamic image URI into clean 800x800 resolution."""
    if not raw_url or not isinstance(raw_url, str):
        return None
    url = raw_url.strip()
    if "{w}x{h}" in url:
        url = url.replace("{w}x{h}", "800x800")
    elif "{w}" in url and "{h}" in url:
        url = url.replace("{w}", "800").replace("{h}", "800")
    return url

def extract_image_url_from_obj(obj):
    """Extracts a valid cover image URL from a dictionary or string, explicitly rejecting waveforms."""
    if not obj:
        return None
    candidate = None
    if isinstance(obj, dict):
        candidate = (
            obj.get("dynamic_uri")
            or obj.get("uri")
            or obj.get("url")
            or obj.get("image_url")
        )
    elif isinstance(obj, str):
        candidate = obj

    if candidate and isinstance(candidate, str):
        c_lower = candidate.lower()
        # Explicitly reject waveforms and 1500x250 audio preview banners
        if "waveform" in c_lower or "1500x250" in c_lower:
            return None
        return format_beatport_image_url(candidate)
    return None

def extract_beatport_cover(node, default_image=None, og_image=None):
    """Targets the release or track cover sleeve using chained key lookups,
    falling back to raw URI, default_image, and OpenGraph meta tags.
    """
    if isinstance(node, dict):
        rel = node.get("release") if isinstance(node.get("release"), dict) else {}
        rel_img = rel.get("image") if isinstance(rel.get("image"), dict) else {}
        node_img = node.get("image") if isinstance(node.get("image"), dict) else {}

        # Chained key lookups for track artwork
        artwork_url = (
            rel_img.get("dynamic_uri")
            or node_img.get("dynamic_uri")
            or rel_img.get("uri")
            or node_img.get("uri")
            or (rel.get("artwork") if isinstance(rel.get("artwork"), str) else (rel.get("artwork") or {}).get("uri"))
            or (rel.get("image_url") if isinstance(rel.get("image_url"), str) else None)
            or (node.get("artwork") if isinstance(node.get("artwork"), str) else (node.get("artwork") or {}).get("uri"))
            or (node.get("cover") if isinstance(node.get("cover"), str) else (node.get("cover") or {}).get("uri"))
            or (node.get("image") if isinstance(node.get("image"), str) else None)
        )
        if artwork_url:
            img = extract_image_url_from_obj(artwork_url)
            if img:
                return img
            # If dynamic URI substitution fails, fall back to the raw URI
            if isinstance(artwork_url, str):
                c_lower = artwork_url.lower()
                if "waveform" not in c_lower and "1500x250" not in c_lower:
                    return artwork_url

    # Fallback to default image (e.g. from parent release)
    if default_image:
        img = extract_image_url_from_obj(default_image)
        if img:
            return img

    # Fallback to standard OpenGraph meta tags (<meta property="og:image" content="...">)
    if og_image:
        img = extract_image_url_from_obj(og_image)
        if img:
            return img
        if isinstance(og_image, str) and "waveform" not in og_image.lower() and "1500x250" not in og_image.lower():
            return og_image

    return None

def parse_beatport_track_node(node, default_image=None):
    """Parses a track entity dictionary into standard ripit track format."""
    if not isinstance(node, dict):
        return None

    title = node.get("name") or node.get("track_name") or node.get("title")
    if not title or not isinstance(title, str):
        return None

    mix = node.get("mix_name") or node.get("mix")
    if mix and isinstance(mix, str) and mix.lower() not in title.lower():
        full_title = f"{title.strip()} ({mix.strip()})"
    else:
        full_title = title.strip()

    artists_raw = node.get("artists", [])
    artist_names = []
    if isinstance(artists_raw, list):
        for a in artists_raw:
            if isinstance(a, dict):
                name = a.get("name") or a.get("artist_name")
                if name:
                    artist_names.append(str(name).strip())
            elif isinstance(a, str) and a.strip():
                artist_names.append(a.strip())
    elif isinstance(artists_raw, str) and artists_raw.strip():
        artist_names.append(artists_raw.strip())

    if not artist_names and node.get("artist_name"):
        artist_names.append(str(node["artist_name"]).strip())

    artist = ", ".join(artist_names) if artist_names else "Unknown Artist"

    bpm = node.get("bpm")
    if bpm is not None:
        try:
            bpm = int(round(float(bpm)))
        except (ValueError, TypeError):
            bpm = None

    # Musical Key extraction: inspect key.get("name") or key_name or key string
    musical_key = None
    key_data = node.get("key")
    if isinstance(key_data, dict):
        musical_key = key_data.get("name")
    elif isinstance(key_data, str) and key_data.strip():
        musical_key = key_data.strip()

    if not musical_key and node.get("key_name"):
        musical_key = str(node.get("key_name")).strip()

    # Genre extraction: inspect genre.get("name") or genres[0].get("name")
    genre = None
    genre_data = node.get("genre")
    if isinstance(genre_data, dict) and genre_data.get("name"):
        genre = str(genre_data["name"]).strip()
    elif isinstance(genre_data, str) and genre_data.strip():
        genre = genre_data.strip()

    if not genre:
        genres_list = node.get("genres") or node.get("sub_genre")
        if isinstance(genres_list, list) and genres_list:
            first_g = genres_list[0]
            if isinstance(first_g, dict) and first_g.get("name"):
                genre = str(first_g["name"]).strip()
            elif isinstance(first_g, str):
                genre = first_g.strip()

    # Target Duration extraction (seconds)
    target_duration = None
    len_ms = node.get("length_ms") or node.get("track_length_ms") or node.get("duration_ms")
    if len_ms:
        try:
            target_duration = int(round(float(len_ms) / 1000.0))
        except (ValueError, TypeError):
            pass
    elif "duration" in node and node["duration"]:
        dur_val = node["duration"]
        try:
            target_duration = int(round(float(dur_val)))
        except (ValueError, TypeError):
            if isinstance(dur_val, str) and ":" in dur_val:
                parts = [int(p) for p in dur_val.split(":") if p.isdigit()]
                if len(parts) == 2:
                    target_duration = parts[0] * 60 + parts[1]
                elif len(parts) == 3:
                    target_duration = parts[0] * 3600 + parts[1] * 60 + parts[2]
    elif "length" in node and node["length"]:
        len_val = node["length"]
        try:
            target_duration = int(round(float(len_val)))
        except (ValueError, TypeError):
            if isinstance(len_val, str) and ":" in len_val:
                parts = [int(p) for p in len_val.split(":") if p.isdigit()]
                if len(parts) == 2:
                    target_duration = parts[0] * 60 + parts[1]
                elif len(parts) == 3:
                    target_duration = parts[0] * 3600 + parts[1] * 60 + parts[2]

    # Artwork URL extraction: target release/track cover sleeve, explicitly excluding waveforms
    image_url = extract_beatport_cover(node, default_image=default_image)

    query = f"{artist} - {full_title}"
    return {
        'title': full_title,
        'artist': artist,
        'bpm': bpm,
        'key': musical_key,
        'genre': genre,
        'artwork_url': image_url,
        'image': image_url,
        'target_duration': target_duration,
        'query': query
    }

def scrape_beatport(url, log_callback=None):
    """Scrapes metadata, mix names, label BPM, musical key, and cover art from Beatport."""
    clean_url = url.split("?")[0]
    try:
        response = requests.get(clean_url, headers=DEFAULT_HEADERS, timeout=15)
        if response.status_code != 200:
            if log_callback:
                log_callback(f"[!] Warning: HTTP {response.status_code} loading Beatport page: {clean_url}")
            return []
    except Exception as req_err:
        if log_callback:
            log_callback(f"[!] Warning: Network error loading Beatport page ({req_err})")
        return []

    soup = BeautifulSoup(response.text, "html.parser")
    items = []
    seen_queries = set()
    is_single_track = "/track/" in clean_url

    # Early extraction of OpenGraph tags for fallback
    og_img_tag = soup.find("meta", property="og:image") or soup.find("meta", attrs={"name": "twitter:image"})
    og_image = og_img_tag.get("content") if og_img_tag else None

    og_title_tag = soup.find("meta", property="og:title") or soup.find("meta", attrs={"name": "twitter:title"})
    og_title = og_title_tag.get("content") if og_title_tag else None

    # 1. Locate __NEXT_DATA__ JSON script tag
    next_data_script = soup.find("script", id="__NEXT_DATA__")
    if next_data_script and next_data_script.string:
        try:
            data = json.loads(next_data_script.string)
            # 2. Access queries in dehydratedState
            page_props = data.get("props", {}).get("pageProps", {})
            queries = page_props.get("dehydratedState", {}).get("queries", [])

            # Default release artwork if available
            release_image = None
            release_obj = page_props.get("release") or page_props.get("data", {}).get("release")
            if isinstance(release_obj, dict):
                release_image = (
                    extract_image_url_from_obj(release_obj.get("image"))
                    or extract_image_url_from_obj(release_obj.get("artwork"))
                    or extract_image_url_from_obj(release_obj.get("image_url"))
                )

            if not release_image and og_image:
                release_image = extract_image_url_from_obj(og_image) or og_image

            # Direct check on page_props for single track or release entity
            if is_single_track:
                track_entity = (
                    page_props.get("track")
                    or page_props.get("data", {}).get("track")
                    or page_props.get("state", {}).get("data", {}).get("track")
                )
                if track_entity and isinstance(track_entity, dict) and ("name" in track_entity or "track_name" in track_entity):
                    parsed = parse_beatport_track_node(track_entity, default_image=release_image, og_image=og_image)
                    if parsed:
                        items.append(parsed)
                        return items
            else:
                if isinstance(release_obj, dict):
                    rel_tracks = release_obj.get("tracks")
                    if isinstance(rel_tracks, dict):
                        rel_tracks = rel_tracks.get("results")
                    if isinstance(rel_tracks, list) and rel_tracks and isinstance(rel_tracks[0], dict):
                        for t in rel_tracks:
                            track_item = parse_beatport_track_node(t, default_image=release_image, og_image=og_image)
                            if track_item and track_item['query'] not in seen_queries:
                                seen_queries.add(track_item['query'])
                                items.append(track_item)
                        if items:
                            return items

            # 3. Loop over queries and inspect data
            for q in queries:
                q_key = q.get("queryKey", [])
                q_key_str = json.dumps(q_key).lower()

                # Explicitly ignore recommendations, similar, or top-ten
                if any(bad in q_key_str for bad in ["recommendations", "similar", "top-ten", "top10", "top-10"]):
                    continue

                q_data = q.get("state", {}).get("data")
                if q_data and isinstance(q_data, dict):
                    candidates = []
                    if "results" in q_data and isinstance(q_data["results"], list):
                        candidates = q_data["results"]
                    elif "data" in q_data and isinstance(q_data["data"], list):
                        candidates = q_data["data"]
                    elif "tracks" in q_data and isinstance(q_data["tracks"], list):
                        candidates = q_data["tracks"]
                    elif "track" in q_data and isinstance(q_data["track"], dict):
                        single_item = parse_beatport_track_node(q_data["track"], default_image=release_image, og_image=og_image)
                        if single_item:
                            items.append(single_item)
                            return items
                    elif "name" in q_data or "track_name" in q_data:
                        single_item = parse_beatport_track_node(q_data, default_image=release_image, og_image=og_image)
                        if single_item:
                            items.append(single_item)
                            return items

                    for item in candidates:
                        if isinstance(item, dict):
                            track_item = parse_beatport_track_node(item, default_image=release_image, og_image=og_image)
                            if track_item and track_item['query'] not in seen_queries:
                                seen_queries.add(track_item['query'])
                                items.append(track_item)

                    if items:
                        return items

                elif isinstance(q_data, list):
                    for item in q_data:
                        if isinstance(item, dict):
                            track_item = parse_beatport_track_node(item, default_image=release_image, og_image=og_image)
                            if track_item and track_item['query'] not in seen_queries:
                                seen_queries.add(track_item['query'])
                                items.append(track_item)
                    if items:
                        return items

        except Exception as json_err:
            if log_callback:
                log_callback(f"[!] Warning: Beatport JSON hydration parsing error ({json_err}). Falling back to HTML and metadata tags.")

    # 4. Fallback HTML Scraping: Target primary tracks table and exclude recommendations
    if not items:
        for rec in soup.select(
            '[data-testid*="recommend"], [data-testid*="similar"], '
            '[class*="recommend"], [class*="similar"], [class*="PeopleAlsoBought"], '
            '[data-testid*="carousel"], section[class*="carousel"]'
        ):
            rec.decompose()

        fallback_art = None
        html_art_el = soup.select_one(
            'img[class*="ReleaseArtwork"], .interior-release-chart-artwork img, '
            'img.interior-release-chart-artwork, [data-testid*="artwork"] img'
        )
        if html_art_el:
            src = html_art_el.get("src") or html_art_el.get("data-src")
            if src and not src.startswith("data:"):
                fallback_art = extract_image_url_from_obj(src)
        if not fallback_art and og_image:
            fallback_art = extract_image_url_from_obj(og_image) or og_image

        if is_single_track:
            h1_title = soup.select_one('h1[class*="Title"], h1[class*="Heading"]')
            artist_div = soup.select_one('div[class*="Artists"], span[class*="Artist"]')
            bpm_div = soup.select_one('div[class*="Bpm"], span[class*="Bpm"]')
            genre_el = soup.select_one('div[class*="Genre"], span[class*="Genre"], a[href*="/genre/"]')
            key_el = soup.select_one('div[class*="Key"], span[class*="Key"]')

            if h1_title and artist_div:
                title = h1_title.get_text(strip=True)
                artist = artist_div.get_text(strip=True)
                bpm = None
                if bpm_div:
                    digits = re.findall(r'\d+', bpm_div.get_text(strip=True))
                    if digits:
                        bpm = int(digits[0])
                genre = genre_el.get_text(strip=True) if genre_el else None
                key = key_el.get_text(strip=True) if key_el else None
                items.append({
                    'title': title,
                    'artist': artist,
                    'bpm': bpm,
                    'key': key,
                    'genre': genre,
                    'target_duration': None,
                    'artwork_url': fallback_art,
                    'image': fallback_art,
                    'query': f"{artist} - {title}"
                })
        else:
            rows = soup.select(
                'div[class*="TracksTable"] [data-testid="tracks-table-row"], '
                'tr[class*="TrackRow"], '
                'table[data-testid*="tracks"] tr[data-testid="tracks-table-row"], '
                'tr[data-testid="tracks-table-row"]'
            )
            for row in rows:
                title_el = row.select_one('[class*="title"], [data-testid*="track-title"], a[href*="/track/"]')
                mix_el = row.select_one('[class*="remix"], [class*="mix"], [data-testid*="track-mix"]')
                artist_el = row.select_one('[class*="artist"], [data-testid*="track-artist"]')
                bpm_el = row.select_one('[class*="bpm"], [data-testid*="track-bpm"]')
                genre_el = row.select_one('[class*="genre"], [data-testid*="track-genre"], a[href*="/genre/"]')
                key_el = row.select_one('[class*="key"], [data-testid*="track-key"]')

                if title_el and artist_el:
                    title = title_el.get_text(strip=True)
                    mix = mix_el.get_text(strip=True) if mix_el else None
                    if mix and mix.lower() not in title.lower():
                        full_title = f"{title} ({mix})"
                    else:
                        full_title = title

                    artist = artist_el.get_text(strip=True)
                    bpm = None
                    if bpm_el:
                        digits = re.findall(r'\d+', bpm_el.get_text(strip=True))
                        if digits:
                            bpm = int(digits[0])
                    genre = genre_el.get_text(strip=True) if genre_el else None
                    key = key_el.get_text(strip=True) if key_el else None

                    query = f"{artist} - {full_title}"
                    if query not in seen_queries:
                        seen_queries.add(query)
                        items.append({
                            'title': full_title,
                            'artist': artist,
                            'bpm': bpm,
                            'key': key,
                            'genre': genre,
                            'target_duration': None,
                            'artwork_url': fallback_art,
                            'image': fallback_art,
                            'query': query
                        })

    # 5. Fallback to standard HTML <title> and <meta> tags
    if not items:
        fallback_art = fallback_art if 'fallback_art' in locals() and fallback_art else (extract_image_url_from_obj(og_image) or og_image)
        raw_page_title = og_title or (soup.find("title").get_text(strip=True) if soup.find("title") else None)
        if raw_page_title:
            clean_t = re.sub(r'\s*\|\s*Beatport.*$', '', raw_page_title, flags=re.IGNORECASE).strip()
            clean_t = re.sub(r'\s*-\s*Beatport.*$', '', clean_t, flags=re.IGNORECASE).strip()
            if " by " in clean_t:
                parts = clean_t.split(" by ")
                title = parts[0].strip()
                artist = parts[1].strip()
            elif " - " in clean_t:
                parts = clean_t.split(" - ")
                artist = parts[0].strip()
                title = " - ".join(parts[1:]).strip()
            else:
                artist = "Unknown Artist"
                title = clean_t

            query = f"{artist} - {title}" if artist != "Unknown Artist" else title
            items.append({
                'title': title,
                'artist': artist,
                'bpm': None,
                'key': None,
                'genre': None,
                'target_duration': None,
                'artwork_url': fallback_art,
                'image': fallback_art,
                'query': query
            })

    if not items and log_callback:
        log_callback(f"[!] Warning: No tracks could be extracted from {url}")

    return items
