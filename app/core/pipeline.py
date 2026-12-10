import os
import re
import json
import subprocess
import yt_dlp
from config import (
    MIN_DURATION_EXTENDED,
    MIN_DURATION_STANDARD,
    MAX_DURATION_SEARCH,
    DURATION_TOLERANCE_SECONDS,
    JPEG_QUALITY,
)
from core.audio import (
    convert_to_aiff,
    get_resource_path,
    get_ffmpeg_path,
    get_ytdlp_path,
    no_window_kwargs,
)
from core.tagger import prepare_artwork, apply_id3_tags, download_artwork
from scrapers import (
    fetch_apple_music_tracks,
    fetch_spotify_tracks,
    scrape_beatport,
)


def sanitize_track_title(title: str) -> str:
    r"""Aggressively purges promotional clutter while strictly preserving DJ mix tags and version descriptors.

    Rules:
    1. Explicitly Protect & Preserve:
       - (* Remix) e.g., (Mall Grab Remix), (Bicep Remix)
       - (* Bootleg) or (Bootleg)
       - (* Edit) or (* Flip)
       - (Extended Mix), (Original Mix), (Club Mix), (Dub Mix), (VIP)
       - (Radio Edit), (Instrumental), (Acapella)
    2. Strip Junk Patterns:
       - Video descriptors: Official Music Video, Music Video, Official Video, Official Audio, Visualizer, Lyric Video, Audio Video, Audio
       - Quality/tech markers: HD, HQ, 4K, 1080p, 2160p, 60fps
       - Marketing/release tags: FREE DOWNLOAD, FREE DL, OUT NOW, PRE-ORDER, STREAM NOW, OUT TODAY
       - YouTube artifacts: Premiere
    3. String Clean-up:
       - Strip OS-illegal filename characters for Windows (< > : " / \ | ? *)
       - Strip leading/trailing hyphens, duplicate spaces, empty brackets () [], and edge whitespace.
    """
    if not title:
        return "Unknown Title"

    clean = str(title).strip()

    # 1. Strip trailing pipe/slash/dash promotional tails (e.g. " | Official Video", " // 4K")
    trailing_junk_pattern = (
        r'\s*(?:[|/]+\s*|\s+[-–—]\s*)'
        r'(?:official\s+)?(?:music\s+)?'
        r'(?:video|audio|visuali[zs]er|lyric\s+video|premiere|4k|hd|hq|1080p|2160p|60fps|'
        r'free\s+download|free\s+dl|out\s+now|pre-?order|stream\s+now|out\s+today).*$'
    )
    clean = re.sub(trailing_junk_pattern, '', clean, flags=re.IGNORECASE).strip()

    # 2. Inspect all bracketed/parenthetical expressions
    # Version/rework indicators to strictly PROTECT and PRESERVE
    rework_regex = re.compile(
        r'\b(?:remix|bootleg|edit|flip|mix|vip|instrumental|acapella|a\s*cappella|rework|dub|version)\b',
        re.IGNORECASE
    )

    # Specific junk contents inside brackets
    junk_inner_patterns = [
        r'^(?:official\s+)?(?:music\s+)?video$',
        r'^music\s+video$',
        r'^(?:official\s+)?audio$',
        r'^(?:official\s+)?visuali[zs]er(?:\s+video)?$',
        r'^(?:official\s+)?lyric\s+(?:video)?$',
        r'^audio\s+video$',
        r'^video$',
        r'^official$',
        r'^(?:4k|2160p|1080p|720p|hd|hq|60fps)$',
        r'^(?:free\s+download|free\s+dl|out\s+now|pre-?order|stream\s+now|out\s+today)$',
        r'^(?:official\s+)?premiere$',
    ]
    junk_inner_regex = re.compile(r'|'.join(f'(?:{p})' for p in junk_inner_patterns), re.IGNORECASE)

    def bracket_sub(match):
        inner = match.group(1).strip()
        # If it's a rework/version indicator, protect and normalize to standard parentheses
        if rework_regex.search(inner):
            return f"({inner})"
        # If it matches any junk pattern, strip it
        if junk_inner_regex.match(inner):
            return ''
        # Return unmodified if it's not recognized junk (e.g. feat. Artist)
        return match.group(0)

    # Process parentheses (...), brackets [...], and braces {...}
    clean = re.sub(r'\(([^\)]*)\)', bracket_sub, clean)
    clean = re.sub(r'\[([^\]]*)\]', bracket_sub, clean)
    clean = re.sub(r'\{([^\}]*)\}', bracket_sub, clean)

    # 3. Strip standalone trailing junk terms (not in brackets)
    trailing_terms = (
        r'(?:\s+[-–—|/]+\s*|\s+)'
        r'(?:official\s+music\s+video|official\s+video|music\s+video|official\s+audio|'
        r'official\s+visuali[zs]er|lyric\s+video|audio\s+video|'
        r'free\s+download|free\s+dl|out\s+now|pre-?order|stream\s+now|out\s+today|premiere)\s*$'
    )
    clean = re.sub(trailing_terms, '', clean, flags=re.IGNORECASE).strip()

    # 4. Strip OS-illegal filename characters for Windows (< > : " / \ | ? *)
    clean = re.sub(r'[<>:"/\\|?*]', '', clean)

    # 5. Clean up empty parentheses, brackets, and braces
    while re.search(r'\(\s*\)|\[\s*\]|\{\s*\}', clean):
        clean = re.sub(r'\(\s*\)|\[\s*\]|\{\s*\}', '', clean)

    # 6. Normalize whitespace
    clean = re.sub(r'\s+', ' ', clean).strip()

    # 7. Strip leading and trailing hyphens, dashes, and edge punctuation
    clean = clean.strip(" -–—_:.,|/\\")

    return clean if clean else "Unknown Title"


def parse_artist_title_from_string(raw_title, uploader=None):
    """Parses raw video/track title into (artist, title) fallback pair.

    Strips video junk patterns (e.g. Official Video, Lyric Video, Visualizer) while
    preserving mix annotations (Extended Mix, Original Mix, Remix, Club Mix, etc.).
    """
    if not raw_title:
        clean_artist = uploader or "Unknown Artist"
        return clean_artist, "Unknown Title"

    title_str = str(raw_title).strip()

    # Normalize uploader if provided (strip " - Topic")
    clean_uploader = None
    if uploader:
        u_str = str(uploader).strip()
        if u_str.endswith(" - Topic"):
            u_str = u_str[:-8].strip()
        clean_uploader = u_str if u_str else None

    # Try splitting "Artist - Title" (allowing en-dash, em-dash, or hyphen with surrounding spaces)
    split_match = re.split(r'\s+[-–—]\s+', title_str, maxsplit=1)
    if len(split_match) == 2:
        candidate_artist = re.sub(r'[<>:"/\\|?*]', '', split_match[0]).strip(" -–—_:")
        candidate_title = sanitize_track_title(split_match[1])
        if candidate_artist and candidate_title:
            return candidate_artist, candidate_title

    # If no hyphen split, use uploader if valid, or fallback to Unknown Artist
    clean_title = sanitize_track_title(title_str)
    if clean_uploader and clean_uploader.lower() not in ("unknown artist", "various artists"):
        return clean_uploader, clean_title

    return "Unknown Artist", clean_title


def extract_info_with_fallback(ydl_opts, url_or_query, download=False, cancel_check=None, log_callback=None):
    """Extracts metadata or downloads audio via yt-dlp.
    
    Attempts execution via external yt-dlp binary (bundled for this OS, or system PATH),
    hiding the console window on Windows. If the binary is missing or execution fails,
    gracefully falls back to the Python yt_dlp library.
    """
    if cancel_check and cancel_check():
        return None

    ytdlp_bin = get_ytdlp_path()
    if ytdlp_bin:
        try:
            extra_kwargs = no_window_kwargs()

            if not download:
                cmd = [ytdlp_bin, '--dump-single-json', '--no-warnings', '--no-playlist']
                if ydl_opts.get('extract_flat'):
                    cmd.append('--flat-playlist')
                cmd.append(url_or_query)
                proc = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    **extra_kwargs
                )
                if proc.returncode == 0 and proc.stdout:
                    return json.loads(proc.stdout)
            else:
                outtmpl = ydl_opts.get('outtmpl', '%(title)s.%(ext)s')
                ffmpeg_bin = get_ffmpeg_path()
                cmd = [
                    ytdlp_bin,
                    '--ffmpeg-location', ffmpeg_bin,
                    '-x', '--audio-format', 'wav',
                    '--no-playlist',
                    '-o', outtmpl,
                    '--print-json',
                    url_or_query
                ]
                proc = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    **extra_kwargs
                )
                if proc.returncode == 0 and proc.stdout:
                    for line in reversed(proc.stdout.strip().splitlines()):
                        try:
                            return json.loads(line)
                        except Exception:
                            continue
        except Exception as err:
            if log_callback:
                log_callback(f"[*] Note: Binary execution notice ({err}); using Python library.")

    # Gracefully fall back to the Python yt_dlp library
    run_opts = dict(ydl_opts)
    if 'ffmpeg_location' not in run_opts:
        run_opts['ffmpeg_location'] = get_ffmpeg_path()

    with yt_dlp.YoutubeDL(run_opts) as ydl:
        return ydl.extract_info(url_or_query, download=download)


def rip_single_track(
    target_query,
    out_dir,
    forced_title=None,
    forced_artist=None,
    forced_bpm=None,
    forced_key=None,
    forced_image=None,
    forced_artwork_url=None,
    forced_genre=None,
    target_duration=None,
    source=None,
    is_search=False,
    prioritize_extended=True,
    export_art=True,
    normalize=False,
    log_callback=None,
    cancel_check=None,
    confirm_callback=None,
    review_queue=None,
    track_meta=None
):
    """Downloads an audio stream, transcodes to AIFF, and embeds complete metadata/artwork."""
    def log(msg):
        if log_callback:
            log_callback(msg)

    def is_cancelled():
        return bool(cancel_check and cancel_check())

    if is_cancelled():
        return False

    def cleanup_artifacts(base_path):
        """Removes any temporary or partial files created for this track."""
        if not base_path:
            return
        for ext in [".wav", ".aiff", ".part", ".ytdl", ".webm", ".m4a", ".mp3"]:
            p = base_path + ext
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

    def ydl_cancel_hook(d):
        if is_cancelled():
            raise Exception("Download cancelled by user.")

    ydl_opts = {
        'format': 'bestaudio/best',
        'outtmpl': os.path.join(out_dir, '%(title)s.%(ext)s'),
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'wav',
        }],
        'ffmpeg_location': get_ffmpeg_path(),
        'noplaylist': True,
        'quiet': True,
        'no_warnings': True,
        'progress_hooks': [ydl_cancel_hook] if cancel_check else []
    }

    info = None
    used_platform = "YouTube"

    if is_search:
        query_to_use = target_query

        if prioritize_extended:
            mix_keywords = ["extended", "club mix", "original mix", "dub mix", "remix"]
            if not any(kw in query_to_use.lower() for kw in mix_keywords):
                query_to_use = f'{query_to_use} "Extended Mix" -loop -"1 hour" -"full set" -"continuous"'

        # Search up to 5 candidates without downloading yet
        search_opts = dict(ydl_opts)
        search_opts['extract_flat'] = False

        yt_query = f"ytsearch5:{query_to_use}"
        log(f"[*] [YouTube] Searching: {query_to_use}")

        search_res = None
        try:
            search_res = extract_info_with_fallback(search_opts, yt_query, download=False, cancel_check=cancel_check, log_callback=log)
        except Exception as e:
            if is_cancelled():
                return
            log(f"[!] YouTube search failed ({e})")

        if is_cancelled():
            return

        entries = [e for e in (search_res.get('entries') or []) if e and e.get('webpage_url')] if search_res else []
        track_display_title = forced_title or target_query

        if target_duration:
            # 1. Look for exact candidates within +/- 8s
            exact_candidates = []
            for entry in entries:
                dur = entry.get('duration') or 0
                diff = abs(dur - target_duration)
                if diff <= DURATION_TOLERANCE_SECONDS:
                    uploader = entry.get('uploader') or entry.get('channel') or ""
                    cand_title = entry.get('title') or ""
                    score = 0
                    if uploader.endswith(" - Topic") or "- Topic" in uploader:
                        score += 20
                    if entry.get('channel_is_verified'):
                        score += 10
                    if "official" in cand_title.lower() or "official" in uploader.lower():
                        score += 5
                    exact_candidates.append((score, -diff, entry))

            if exact_candidates:
                exact_candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
                best_entry = exact_candidates[0][2]
                dur = best_entry.get('duration') or 0
                log(f"[✓] Matched valid track ({int(dur // 60)}m {int(dur % 60)}s, target ~{int(target_duration)}s): {best_entry.get('title')}")
                if is_cancelled():
                    return
                try:
                    info = extract_info_with_fallback(ydl_opts, best_entry['webpage_url'], download=True, cancel_check=cancel_check, log_callback=log)
                except Exception as e:
                    if is_cancelled():
                        return
                    log(f"[!] Download failed ({e})")
            else:
                # No candidates matched within +/- 8s
                if entries:
                    closest_entry = min(entries, key=lambda e: abs((e.get('duration') or 0) - target_duration))
                    closest_dur = int(closest_entry.get('duration') or 0)
                    closest_title = closest_entry.get('title') or "Unknown Candidate"
                    closest_url = closest_entry.get('webpage_url') or closest_entry.get('url')

                    display_name = f"{forced_artist} - {forced_title}" if (forced_artist and forced_title) else track_display_title

                    # Non-Blocking Auto-Bypass to Review Queue
                    if review_queue is not None:
                        track_item = track_meta.copy() if (track_meta and isinstance(track_meta, dict)) else {
                            'title': forced_title or track_display_title,
                            'artist': forced_artist,
                            'query': target_query,
                            'forced_artwork_url': forced_artwork_url or forced_image,
                            'image': forced_image,
                            'bpm': forced_bpm,
                            'key': forced_key,
                            'genre': forced_genre,
                            'target_duration': target_duration,
                            'source': source,
                            'normalize': normalize,
                        }
                        review_queue.append({
                            'track_info': track_item,
                            'best_candidate': {
                                'title': closest_title,
                                'url': closest_url,
                                'duration': closest_dur,
                                'entry': closest_entry,
                            },
                            'expected_duration': int(target_duration)
                        })
                        log(f"[!] Duration mismatch for '{display_name}'. Queued for post-batch review.")
                        return False

                    elif confirm_callback:
                        if is_cancelled():
                            return False

                        confirmed = confirm_callback(
                            track_display_title,
                            int(target_duration),
                            closest_title,
                            closest_dur
                        )

                        if is_cancelled():
                            return False

                        if confirmed:
                            log(f"[*] Proceeding with fallback candidate ({int(closest_dur // 60)}m {int(closest_dur % 60)}s): {closest_title}")
                            try:
                                info = extract_info_with_fallback(ydl_opts, closest_entry['webpage_url'], download=True, cancel_check=cancel_check, log_callback=log)
                            except Exception as e:
                                if is_cancelled():
                                    return False
                                log(f"[!] Fallback download failed ({e})")
                        else:
                            log(f"[-] Skipped '{track_display_title}' (no duration match)")
                            return False
                    else:
                        log(f"[-] Skipped '{track_display_title}' (no duration match)")
                        return False
                else:
                    log(f"[-] No YouTube results found for '{track_display_title}'")
                    return False

        else:
            # Standard duration bounds fallback when target_duration is not provided
            for entry in entries:
                dur = entry.get('duration') or 0
                min_dur = MIN_DURATION_EXTENDED if prioritize_extended else MIN_DURATION_STANDARD
                max_dur = MAX_DURATION_SEARCH

                if min_dur <= dur <= max_dur:
                    log(f"[✓] Matched valid track ({int(dur // 60)}m {int(dur % 60)}s): {entry.get('title')}")
                    if is_cancelled():
                        return
                    try:
                        info = extract_info_with_fallback(ydl_opts, entry['webpage_url'], download=True, cancel_check=cancel_check, log_callback=log)
                        break
                    except Exception as e:
                        if is_cancelled():
                            return
                        log(f"[!] Download failed ({e})")
                else:
                    log(f"[-] Skipping '{entry.get('title')}' (Duration: {int(dur // 60)}m {int(dur % 60)}s out of bounds)")

            # Fallback to standard query if extended mix yielded no valid candidates
            if not info and prioritize_extended:
                if is_cancelled():
                    return
                log(f"[!] No suitable extended mix found. Retrying standard: {target_query}")
                try:
                    fallback_res = extract_info_with_fallback(ydl_opts, f"ytsearch1:{target_query}", download=True, cancel_check=cancel_check, log_callback=log)
                    if fallback_res and 'entries' in fallback_res and fallback_res['entries']:
                        info = fallback_res['entries'][0]
                    elif fallback_res:
                        info = fallback_res
                except Exception:
                    pass

            # Fallback to SoundCloud
            if not info:
                if is_cancelled():
                    return
                sc_query = f"scsearch1:{target_query}"
                log(f"[!] No match on YouTube. Falling back to [SoundCloud]: {target_query}")
                try:
                    res = extract_info_with_fallback(ydl_opts, sc_query, download=True, cancel_check=cancel_check, log_callback=log)
                    if res and 'entries' in res and len(res['entries']) > 0 and res['entries'][0]:
                        info = res['entries'][0]
                        used_platform = "SoundCloud"
                    elif res:
                        info = res
                        used_platform = "SoundCloud"
                except Exception as e:
                    if is_cancelled():
                        return
                    log(f"[!] SoundCloud fallback failed ({e})")
    else:
        if is_cancelled():
            return
        log(f"[*] Downloading direct link: {target_query}")
        try:
            info = extract_info_with_fallback(ydl_opts, target_query, download=True, cancel_check=cancel_check, log_callback=log)
            if info and 'entries' in info and len(info['entries']) > 0:
                info = info['entries'][0]
        except Exception as e:
            if is_cancelled():
                return
            log(f"[!] Direct download failed ({e})")
            raise

    if is_cancelled():
        return

    if not info:
        log(f"[!] Could not obtain audio stream for {target_query}")
        return

    # Detect platform
    extractor_str = ((info.get('extractor_key') or info.get('extractor') or "") if info else "").lower()
    if "soundcloud" in extractor_str or "soundcloud.com" in str(target_query).lower():
        used_platform = "SoundCloud"
    elif "youtube" in extractor_str or "youtu.be" in str(target_query).lower() or "youtube.com" in str(target_query).lower():
        used_platform = "YouTube"
    elif info.get('extractor_key'):
        used_platform = info['extractor_key']

    # Determine genre with SoundCloud extraction and fallback
    genre = forced_genre
    if not genre and info:
        if used_platform == "SoundCloud" or "soundcloud" in extractor_str:
            sc_genre = info.get('genre')
            if not sc_genre:
                tags = info.get('tags')
                if isinstance(tags, list) and tags:
                    sc_genre = tags[0]
                elif isinstance(tags, str) and tags.strip():
                    sc_genre = tags.split(",")[0].strip()
            if sc_genre:
                genre = str(sc_genre).strip()

        if not genre and info.get('genre'):
            genre = str(info.get('genre')).strip()

    # Determine dynamic source comment
    if source and source in ("Beatport", "Apple Music", "Spotify"):
        comment_text = f"ripit | {source}"
    else:
        comment_text = f"ripit | {used_platform}"

    # Extract names & paths
    filename = None
    if info and isinstance(info, dict):
        filename = info.get('_filename') or info.get('filepath')
    if not filename:
        try:
            filename = yt_dlp.YoutubeDL(ydl_opts).prepare_filename(info)
        except Exception:
            safe_title = re.sub(r'[<>:"/\\|?*]', '', str((info.get('title') if info else None) or 'track')).strip()
            filename = os.path.join(out_dir, f"{safe_title}.wav")
    base_path = os.path.splitext(filename)[0]
    wav_path = base_path + ".wav"
    aiff_path = base_path + ".aiff"

    if is_cancelled():
        cleanup_artifacts(base_path)
        return

    raw_title_candidate = (info.get('title') if info else None) or 'Unknown Title'
    raw_uploader_candidate = (info.get('uploader') or info.get('creator') or info.get('channel') if info else None)
    parsed_artist, parsed_title = parse_artist_title_from_string(raw_title_candidate, uploader=raw_uploader_candidate)

    # Prioritize forced values, then explicit metadata fields, then regex fallbacks
    title_candidate = forced_title or (info.get('track') if info else None) or (parsed_title if parsed_title else raw_title_candidate)
    title = sanitize_track_title(title_candidate)

    if forced_artist:
        artist = forced_artist
    elif info and info.get('artist'):
        artist = info.get('artist')
    elif parsed_artist and parsed_artist.lower() != "unknown artist":
        artist = parsed_artist
    elif raw_uploader_candidate:
        u = str(raw_uploader_candidate).strip()
        if u.endswith(" - Topic"):
            u = u[:-8].strip()
        artist = u
    else:
        artist = "Unknown Artist"

    bpm = forced_bpm or (info.get('bpm') if info else None)
    key = forced_key or (info.get('key') or info.get('musical_key') or info.get('initial_key') if info else None)

    # Transcode WAV to AIFF
    try:
        convert_to_aiff(wav_path, aiff_path, normalize=normalize, log_callback=log_callback)
    except Exception as e:
        if is_cancelled():
            cleanup_artifacts(base_path)
            return
        raise

    # Format on-disk destination filename with sanitized title and artist
    clean_artist_file = re.sub(r'[<>:"/\\|?*]', '', str(artist)).strip(" -–—_:")
    clean_title_file = sanitize_track_title(title)
    if clean_artist_file and clean_artist_file.lower() not in ("unknown artist", "various artists"):
        dest_filename = f"{clean_artist_file} - {clean_title_file}.aiff"
    else:
        dest_filename = f"{clean_title_file}.aiff"

    dest_filename = re.sub(r'[<>:"/\\|?*]', '', dest_filename).strip()
    dest_aiff_path = os.path.join(out_dir, dest_filename)

    if os.path.abspath(dest_aiff_path) != os.path.abspath(aiff_path):
        try:
            if os.path.exists(dest_aiff_path):
                os.remove(dest_aiff_path)
            os.rename(aiff_path, dest_aiff_path)
            aiff_path = dest_aiff_path
        except Exception as rename_err:
            log(f"[*] Note renaming on-disk file: {rename_err}")

    if is_cancelled():
        cleanup_artifacts(base_path)
        if os.path.exists(aiff_path):
            try:
                os.remove(aiff_path)
            except Exception:
                pass
        return

    # Collect and format album artwork
    clean_jpeg_bytes = None
    target_art_url = forced_artwork_url or forced_image

    if target_art_url:
        source_label = "official platform artwork" if source in ("Beatport", "Apple Music", "Spotify") else "artwork"
        log(f"[*] Fetching {source_label}: {target_art_url}")
        clean_jpeg_bytes = download_artwork(target_art_url, quality=JPEG_QUALITY, log_callback=log_callback)
        if clean_jpeg_bytes:
            log(f"[✓] Successfully retrieved {source_label}.")
        else:
            log(f"[!] {source_label.capitalize()} failed to download. Checking fallbacks...")

    # Fallback: Check thumbnail candidates from downloaded stream info
    if not clean_jpeg_bytes and info:
        yt_candidates = []
        if info.get('thumbnail'):
            yt_candidates.append(info.get('thumbnail'))
        if info.get('thumbnails'):
            for t in reversed(info['thumbnails']):
                u = t.get('url')
                if u and u not in yt_candidates:
                    yt_candidates.append(u)

        if yt_candidates:
            clean_jpeg_bytes = prepare_artwork(yt_candidates, quality=JPEG_QUALITY, log_callback=log_callback)

    # Fallback: Deep thumbnail extraction if still missing
    if not clean_jpeg_bytes:
        video_url = (info.get('webpage_url') if info else None) or (target_query if str(target_query).startswith("http") else None)
        if video_url:
            log(f"[*] Querying deep thumbnail candidate for {video_url}...")
            try:
                deep_info = extract_info_with_fallback({'quiet': True, 'no_warnings': True}, video_url, download=False, cancel_check=cancel_check, log_callback=log)
                if deep_info:
                        deep_candidates = []
                        if deep_info.get('thumbnail'):
                            deep_candidates.append(deep_info['thumbnail'])
                        if deep_info.get('thumbnails'):
                            for t in reversed(deep_info['thumbnails']):
                                u = t.get('url')
                                if u and u not in deep_candidates:
                                    deep_candidates.append(u)
                        if deep_candidates:
                            clean_jpeg_bytes = prepare_artwork(deep_candidates, quality=JPEG_QUALITY, log_callback=log_callback)
            except Exception as deep_art_err:
                log(f"[!] Deep thumbnail query failed: {deep_art_err}")

    if is_cancelled():
        cleanup_artifacts(base_path)
        return

    # Apply ID3v2.4 tags
    try:
        apply_id3_tags(
            aiff_path=aiff_path,
            title=title,
            artist=artist,
            bpm=bpm,
            key=key,
            genre=genre,
            comment=comment_text,
            artwork_bytes=clean_jpeg_bytes,
            export_art=export_art,
            log_callback=log_callback
        )
        bpm_str = f" | BPM: {bpm}" if bpm else ""
        key_str = f" | Key: {key}" if key else ""
        genre_str = f" | Genre: {genre}" if genre else ""
        log(f"[✓] [{used_platform}] Saved: {title}{bpm_str}{key_str}{genre_str} ({comment_text})")
        return True
    except Exception as e:
        log(f"[!] Tagging error: {e}")
        return False

def process_pipeline(
    url,
    out_dir,
    prioritize_extended=True,
    export_art=True,
    normalize=False,
    log_callback=None,
    progress_callback=None,
    cancel_check=None,
    confirm_callback=None,
    review_callback=None
):
    """Processes any input URL (Apple Music, Spotify, Beatport, or direct link)."""
    os.makedirs(out_dir, exist_ok=True)
    def log(msg):
        if log_callback:
            log_callback(msg)

    def set_progress(val):
        if progress_callback:
            progress_callback(val)

    def is_cancelled():
        return bool(cancel_check and cancel_check())

    review_queue = []
    downloaded_count = 0

    if is_cancelled():
        return {'downloaded_count': 0, 'review_queue': [], 'summary': 'Cancelled by user.'}

    if "music.apple.com" in url:
        log("[*] Apple Music link recognized. Extracting tracklist...")
        tracks = []
        try:
            tracks = fetch_apple_music_tracks(url)
        except Exception as e:
            log(f"[!] Apple Music metadata extraction warning ({e}). Falling back to stream search.")

        if tracks:
            total = len(tracks)
            log(f"[*] Found {total} track(s). Resolving audio streams...")
            for idx, t in enumerate(tracks, 1):
                if is_cancelled():
                    break
                try:
                    success = rip_single_track(
                        target_query=t['query'],
                        out_dir=out_dir,
                        forced_title=t.get('title'),
                        forced_artist=t.get('artist'),
                        forced_bpm=None,
                        forced_artwork_url=t.get('forced_artwork_url') or t.get('artwork_url') or t.get('image'),
                        forced_image=t.get('image'),
                        forced_genre=t.get('genre'),
                        target_duration=t.get('target_duration'),
                        source="Apple Music",
                        is_search=True,
                        prioritize_extended=prioritize_extended,
                        export_art=export_art,
                        normalize=normalize,
                        log_callback=log_callback,
                        cancel_check=cancel_check,
                        confirm_callback=confirm_callback,
                        review_queue=review_queue,
                        track_meta=t
                    )
                    if success:
                        downloaded_count += 1
                except Exception as track_err:
                    log(f"[!] Track processing warning for '{t.get('title', 'Track')}': {track_err}. Continuing queue.")
                if is_cancelled():
                    break
                set_progress(idx / total)
        else:
            log("[*] Metadata extraction returned no tracks. Seamlessly falling back to direct stream search with title sanitization...")
            clean_url = url.split("?")[0].rstrip("/")
            slug = clean_url.split("/")[-1].replace("-", " ")
            fallback_query = slug or url
            try:
                success = rip_single_track(
                    target_query=fallback_query,
                    out_dir=out_dir,
                    source="Apple Music",
                    is_search=True,
                    prioritize_extended=prioritize_extended,
                    export_art=export_art,
                    normalize=normalize,
                    log_callback=log_callback,
                    cancel_check=cancel_check,
                    confirm_callback=confirm_callback,
                    review_queue=review_queue
                )
                if success:
                    downloaded_count += 1
            except Exception as rip_err:
                log(f"[!] Direct fallback rip error: {rip_err}")
            set_progress(1.0)

    elif "spotify.com" in url or url.startswith("spotify:"):
        log("[*] Spotify link recognized. Extracting tracks...")
        tracks = []
        item_type = "track"
        try:
            item_type, tracks = fetch_spotify_tracks(url)
        except Exception as e:
            log(f"[!] Spotify metadata extraction warning ({e}). Falling back to stream search.")

        if tracks:
            total = len(tracks)
            log(f"[*] Found {total} track(s) from Spotify {item_type}. Resolving audio streams...")
            for idx, t in enumerate(tracks, 1):
                if is_cancelled():
                    break
                try:
                    success = rip_single_track(
                        target_query=t['query'],
                        out_dir=out_dir,
                        forced_title=t.get('title'),
                        forced_artist=t.get('artist'),
                        forced_bpm=None,
                        forced_artwork_url=t.get('forced_artwork_url') or t.get('artwork_url') or t.get('image'),
                        forced_image=t.get('image'),
                        forced_genre=t.get('genre'),
                        target_duration=t.get('target_duration'),
                        source="Spotify",
                        is_search=True,
                        prioritize_extended=prioritize_extended,
                        export_art=export_art,
                        normalize=normalize,
                        log_callback=log_callback,
                        cancel_check=cancel_check,
                        confirm_callback=confirm_callback,
                        review_queue=review_queue,
                        track_meta=t
                    )
                    if success:
                        downloaded_count += 1
                except Exception as track_err:
                    log(f"[!] Track processing warning for '{t.get('title', 'Track')}': {track_err}. Continuing queue.")
                if is_cancelled():
                    break
                set_progress(idx / total)
        else:
            log("[*] Metadata extraction returned no tracks. Seamlessly falling back to direct stream search with title sanitization...")
            clean_url = url.split("?")[0].rstrip("/")
            slug = clean_url.split("/")[-1].replace("-", " ")
            fallback_query = slug or url
            try:
                success = rip_single_track(
                    target_query=fallback_query,
                    out_dir=out_dir,
                    source="Spotify",
                    is_search=True,
                    prioritize_extended=prioritize_extended,
                    export_art=export_art,
                    normalize=normalize,
                    log_callback=log_callback,
                    cancel_check=cancel_check,
                    confirm_callback=confirm_callback,
                    review_queue=review_queue
                )
                if success:
                    downloaded_count += 1
            except Exception as rip_err:
                log(f"[!] Direct fallback rip error: {rip_err}")
            set_progress(1.0)

    elif "beatport.com" in url:
        log("[*] Beatport link recognized. Extracting tracklist & metadata...")
        tracks = []
        try:
            tracks = scrape_beatport(url, log_callback=log)
        except Exception as e:
            log(f"[!] Beatport metadata scraping warning ({e}). Falling back to stream search.")

        if tracks:
            total = len(tracks)
            log(f"[*] Found {total} track(s) on Beatport.")
            for idx, t in enumerate(tracks, 1):
                if is_cancelled():
                    break
                try:
                    success = rip_single_track(
                        target_query=t['query'],
                        out_dir=out_dir,
                        forced_title=t.get('title'),
                        forced_artist=t.get('artist'),
                        forced_bpm=t.get('bpm'),
                        forced_key=t.get('key'),
                        forced_artwork_url=t.get('forced_artwork_url') or t.get('artwork_url') or t.get('image'),
                        forced_image=t.get('image'),
                        forced_genre=t.get('genre'),
                        target_duration=t.get('target_duration'),
                        source="Beatport",
                        is_search=True,
                        prioritize_extended=prioritize_extended,
                        export_art=export_art,
                        normalize=normalize,
                        log_callback=log_callback,
                        cancel_check=cancel_check,
                        confirm_callback=confirm_callback,
                        review_queue=review_queue,
                        track_meta=t
                    )
                    if success:
                        downloaded_count += 1
                except Exception as track_err:
                    log(f"[!] Track processing warning for '{t.get('title', 'Track')}': {track_err}. Continuing queue.")
                if is_cancelled():
                    break
                set_progress(idx / total)
        else:
            log("[*] Metadata scraping returned no tracks. Seamlessly falling back to direct stream search with title sanitization...")
            clean_url = url.split("?")[0].rstrip("/")
            slug = clean_url.split("/")[-1].replace("-", " ")
            fallback_query = slug or url
            try:
                success = rip_single_track(
                    target_query=fallback_query,
                    out_dir=out_dir,
                    source="Beatport",
                    is_search=True,
                    prioritize_extended=prioritize_extended,
                    export_art=export_art,
                    normalize=normalize,
                    log_callback=log_callback,
                    cancel_check=cancel_check,
                    confirm_callback=confirm_callback,
                    review_queue=review_queue
                )
                if success:
                    downloaded_count += 1
            except Exception as rip_err:
                log(f"[!] Direct fallback rip error: {rip_err}")
            set_progress(1.0)

    else:
        # Direct YouTube, SoundCloud, or single/playlist audio link
        log("[*] Direct audio link recognized. Inspecting stream structure...")
        check_opts = {
            'extract_flat': 'in_playlist',
            'quiet': True,
            'no_warnings': True,
        }
        playlist_info = None
        try:
            playlist_info = extract_info_with_fallback(check_opts, url, download=False, cancel_check=cancel_check, log_callback=log)
        except Exception as e:
            log(f"[*] Stream check note: {e}")

        entries = (playlist_info.get('entries') if playlist_info and isinstance(playlist_info.get('entries'), list) else []) or []
        entries = [e for e in entries if e]

        if entries and len(entries) > 1:
            total = len(entries)
            log(f"[*] Playlist recognized with {total} tracks. Processing each track individually...")

            for idx, entry in enumerate(entries, 1):
                if is_cancelled():
                    break

                # Resolve video URL
                video_url = entry.get('webpage_url') or entry.get('url')
                if video_url and not video_url.startswith("http"):
                    video_url = f"https://www.youtube.com/watch?v={video_url}"
                elif not video_url and entry.get('id'):
                    video_url = f"https://www.youtube.com/watch?v={entry.get('id')}"

                if not video_url:
                    continue

                # Ensure deep metadata & thumbnail resolution for every track in the playlist
                thumb_url = entry.get('thumbnail')
                if not thumb_url and entry.get('thumbnails'):
                    thumb_url = entry['thumbnails'][-1].get('url')

                deep_info = None
                if not thumb_url or not entry.get('title') or not entry.get('duration'):
                    try:
                        deep_info = extract_info_with_fallback({'quiet': True, 'no_warnings': True}, video_url, download=False, cancel_check=cancel_check, log_callback=log)
                        if deep_info:
                                if not thumb_url:
                                    thumb_url = deep_info.get('thumbnail')
                                    if not thumb_url and deep_info.get('thumbnails'):
                                        thumb_url = deep_info['thumbnails'][-1].get('url')
                    except Exception as deep_err:
                        log(f"[!] Deep info extraction notice for track {idx}: {deep_err}")

                active_entry = deep_info or entry
                raw_title = active_entry.get('title') or f"Track {idx}"
                raw_uploader = active_entry.get('uploader') or active_entry.get('channel')
                parsed_artist, parsed_title = parse_artist_title_from_string(raw_title, uploader=raw_uploader)

                log(f"\n[{idx}/{total}] Processing playlist item: {parsed_artist} - {parsed_title}")

                active_meta = {
                    'title': parsed_title,
                    'artist': parsed_artist,
                    'bpm': active_entry.get('bpm'),
                    'key': active_entry.get('key') or active_entry.get('musical_key'),
                    'forced_artwork_url': thumb_url,
                    'genre': active_entry.get('genre'),
                    'target_duration': active_entry.get('duration'),
                    'source': "Direct Stream",
                    'query': video_url,
                }

                try:
                    success = rip_single_track(
                        target_query=video_url,
                        out_dir=out_dir,
                        forced_title=parsed_title,
                        forced_artist=parsed_artist,
                        forced_bpm=active_entry.get('bpm'),
                        forced_key=active_entry.get('key') or active_entry.get('musical_key'),
                        forced_artwork_url=thumb_url,
                        forced_genre=active_entry.get('genre'),
                        target_duration=active_entry.get('duration'),
                        source="Direct Stream",
                        is_search=False,
                        prioritize_extended=prioritize_extended,
                        export_art=export_art,
                        normalize=normalize,
                        log_callback=log_callback,
                        cancel_check=cancel_check,
                        confirm_callback=confirm_callback,
                        review_queue=review_queue,
                        track_meta=active_meta
                    )

                    if success:
                        downloaded_count += 1
                except Exception as item_err:
                    log(f"[!] Playlist item processing warning for '{parsed_title}': {item_err}. Continuing queue.")
                if is_cancelled():
                    break
                set_progress(idx / total)
        else:
            # Single stream direct link
            success = rip_single_track(
                target_query=url,
                out_dir=out_dir,
                source="Direct Stream",
                is_search=False,
                prioritize_extended=prioritize_extended,
                export_art=export_art,
                normalize=normalize,
                log_callback=log_callback,
                cancel_check=cancel_check,
                confirm_callback=confirm_callback,
                review_queue=review_queue
            )
            if success:
                downloaded_count += 1
            if is_cancelled():
                return {'downloaded_count': downloaded_count, 'review_queue': review_queue, 'summary': 'Cancelled by user.'}
            set_progress(1.0)

    if is_cancelled():
        return {'downloaded_count': downloaded_count, 'review_queue': review_queue, 'summary': 'Cancelled by user.'}

    summary_msg = f"Finished! {downloaded_count} downloaded, {len(review_queue)} queued for review."
    log(f"\n[✓] {summary_msg}\n")
    if not review_queue:
        log("[✓] All jobs complete! Drag files into rekordbox.\n")

    result_data = {
        'downloaded_count': downloaded_count,
        'review_queue': review_queue,
        'summary': summary_msg,
    }

    if review_callback and review_queue:
        review_callback(review_queue, result_data)

    return result_data

# Backward-compatible alias
process_input = process_pipeline
