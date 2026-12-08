import os
import io
import re
import requests
from PIL import Image
from mutagen.aiff import AIFF
from mutagen.id3 import TIT2, TPE1, TBPM, APIC, COMM, TCON, TKEY
from config import DEFAULT_HEADERS, MAX_ARTWORK_DIMENSION, JPEG_QUALITY


def process_image_bytes(image_data, target_dim=MAX_ARTWORK_DIMENSION, quality=JPEG_QUALITY):
    """Processes raw image bytes through Pillow: converts to RGB, crops/resizes to 800x800 square,

    and encodes as a non-progressive baseline JPEG.
    """
    if not image_data:
        return None
    try:
        with Image.open(io.BytesIO(image_data)) as img_raw:
            # 1. Convert to clean RGB (removes alpha/palette/CMYK)
            # Handle transparency properly: composite onto a solid black background (0, 0, 0)
            if img_raw.mode in ("RGBA", "LA"):
                img_rgb = Image.new("RGB", img_raw.size, (0, 0, 0))
                img_rgb.paste(img_raw, mask=img_raw.split()[-1])
            elif img_raw.mode == "P":
                img_converted = img_raw.convert("RGBA")
                img_rgb = Image.new("RGB", img_raw.size, (0, 0, 0))
                img_rgb.paste(img_converted, mask=img_converted.split()[-1])
            elif "A" in img_raw.mode:
                img_converted = img_raw.convert("RGBA")
                img_rgb = Image.new("RGB", img_raw.size, (0, 0, 0))
                img_rgb.paste(img_converted, mask=img_converted.split()[-1])
            elif img_raw.mode != "RGB":
                img_rgb = img_raw.convert("RGB")
            else:
                img_rgb = img_raw.copy()

            # 2. Crop to 1:1 square (maintaining center crop)
            w, h = img_rgb.size
            if w > h:
                left = (w - h) // 2
                img_rgb = img_rgb.crop((left, 0, left + h, h))
            elif h > w:
                top = (h - w) // 2
                img_rgb = img_rgb.crop((0, top, w, top + w))

            # 3. Resize to target dimensions (minimum 800x800)
            final_dim = max(target_dim or 800, 800)
            img_rgb = img_rgb.resize((final_dim, final_dim), Image.Resampling.LANCZOS)

            # 4. Save to BytesIO buffer as strictly baseline, non-progressive JPEG
            out_buffer = io.BytesIO()
            img_rgb.save(
                out_buffer,
                format="JPEG",
                quality=quality,
                progressive=False,     # Rekordbox & CDJs require baseline non-progressive JPEGs
                optimize=False,
                subsampling=0          # Standard 4:4:4 chroma subsampling
            )
            return out_buffer.getvalue()
    except Exception:
        return None


def download_artwork(url, target_dim=MAX_ARTWORK_DIMENSION, quality=JPEG_QUALITY, log_callback=None):
    """Downloads an image from URL and formats it using Pillow into compliant JPEG bytes."""
    if not url:
        return None
    try:
        resp = requests.get(url, timeout=10, headers=DEFAULT_HEADERS)
        if resp.status_code == 200 and resp.content:
            buf = process_image_bytes(resp.content, target_dim=target_dim, quality=quality)
            if buf:
                return buf
            elif log_callback:
                log_callback(f"[!] Image processing failed for artwork from {url}")
        else:
            if log_callback:
                log_callback(f"[!] HTTP {resp.status_code} fetching artwork from {url}")
    except Exception as e:
        if log_callback:
            log_callback(f"[!] Failed to download artwork from {url}: {e}")
    return None


def prepare_artwork(candidate_urls, target_dim=MAX_ARTWORK_DIMENSION, quality=JPEG_QUALITY, log_callback=None):
    """Iterates through candidate artwork URLs and returns formatted baseline JPEG bytes for the first valid image."""
    for url_candidate in candidate_urls:
        if not url_candidate:
            continue
        artwork_bytes = download_artwork(url_candidate, target_dim=target_dim, quality=quality, log_callback=log_callback)
        if artwork_bytes:
            return artwork_bytes
    return None


def apply_id3_tags(aiff_path, title, artist, bpm=None, key=None, genre=None, comment=None, artwork_bytes=None, export_art=False, log_callback=None):
    """Writes Rekordbox-compliant ID3v2.4 tags and album artwork to an AIFF file."""
    audio = AIFF(aiff_path)
    if audio.tags is None:
        audio.add_tags()

    audio.tags.add(TIT2(encoding=3, text=title))
    audio.tags.add(TPE1(encoding=3, text=artist))
    if bpm:
        audio.tags.add(TBPM(encoding=3, text=str(bpm)))
    if key:
        audio.tags.add(TKEY(encoding=3, text=str(key)))
    if genre:
        audio.tags.add(TCON(encoding=3, text=str(genre)))

    # Dynamic source comment (ID3 COMM)
    if comment:
        audio.tags.add(
            COMM(
                encoding=3,
                lang="eng",
                desc="",
                text=comment
            )
        )

    if artwork_bytes:
        # 1. Export companion image file (.jpg) alongside the AIFF file as "Artist - Title.jpg"
        if export_art:
            clean_artist = re.sub(r'[\\/*?:"<>|]', "", str(artist)).strip()
            clean_title = re.sub(r'[\\/*?:"<>|]', "", str(title)).strip()
            art_filename = f"{clean_artist} - {clean_title}.jpg" if clean_artist and clean_title else os.path.splitext(os.path.basename(aiff_path))[0] + ".jpg"
            art_path = os.path.join(os.path.dirname(aiff_path), art_filename)
            try:
                with open(art_path, "wb") as f_art:
                    f_art.write(artwork_bytes)
                if log_callback:
                    log_callback(f"[✓] Exported artwork: {art_filename}")
            except Exception as art_write_err:
                if log_callback:
                    log_callback(f"[!] Artwork file export error: {art_write_err}")

        # 2. Embed into AIFF ID3 tags with desc='Cover'
        try:
            audio.tags.add(
                APIC(
                    encoding=3,           # UTF-8
                    mime="image/jpeg",    # Standard JPEG
                    type=3,               # Front Cover
                    desc="Cover",         # Standard Cover description
                    data=artwork_bytes
                )
            )
            if log_callback:
                log_callback(f"[✓] Embedded ID3v2.4 APIC cover artwork ({len(artwork_bytes)} bytes)")
        except Exception as apic_err:
            if log_callback:
                log_callback(f"[!] Failed to embed APIC artwork into {os.path.basename(aiff_path)}: {apic_err}")
    else:
        if log_callback:
            log_callback(f"[!] Artwork could not be retrieved for {os.path.basename(aiff_path)}")

    # Force ID3v2.4 container version (Rekordbox official spec for AIFF)
    audio.save(v2_version=4)
