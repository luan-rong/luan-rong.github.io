"""Find photographs for the static gallery; Pillow is used at build time to make fast, aspect-correct WebP previews.

Drop jpg/jpeg/png/webp/avif files in public/photos/ to publish them.
Optional labels in data/photography.json are matched by relative filename.
Camera, lens, date and exposure come from EXIF; location (GPS) data is never read.
"""
from __future__ import annotations

import re
from hashlib import file_digest
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.avif'}
ALLOWED_ORIENTATIONS = {'portrait', 'landscape', 'square', 'wide'}
# Names cameras and phones give files (IMG_6434, DSC01234, _MG_1234, PXL_2023…, 20230806_091949, P1012345):
# they make poor titles, so such photos stay untitled unless data/photography.json names them.
CAMERA_FILENAME = re.compile(
    r'(?:_?(?:IMG|DSC[FN]?|MG|DJI|PXL|GOPR|MVIMG|SAM|CIMG|PICT|DCIM)[_-]?\d[\w-]*|P\d{7}|\d{8}[_-]\d{6}\w*)',
    re.IGNORECASE)


def parse_date(value: str) -> tuple[str, str]:
    """Return an ISO-sortable date and a human-readable date (or both empty)."""
    value = str(value or '').strip()
    for fmt, pad in (('%Y-%m-%d', ''), ('%Y-%m', '-01'), ('%Y', '-01-01')):
        try:
            day = datetime.strptime(value, fmt)
            if day.strftime(fmt) == value:
                return value + pad, day.strftime('%b %Y' if fmt != '%Y' else '%Y')
        except ValueError:
            pass
    return '', ''


def fallback_title(stem: str) -> str:
    value = re.sub(r'^\d{4}[-_]\d{2}[-_]\d{2}[-_]', '', stem)
    value = re.sub(r'[_-]+', ' ', value).strip()
    return value.title() or 'Untitled moment'


def is_camera_filename(stem: str) -> bool:
    return bool(CAMERA_FILENAME.fullmatch(stem.strip()))


def _number(value) -> str:
    """5.6 -> '5.6', 13.0 -> '13'."""
    return f"{float(value):.1f}".rstrip('0').rstrip('.')


def format_exposure(seconds) -> str:
    """0.00125 -> '1/800s', 0.5 -> '1/2s', 0.3 -> '0.3s', 2.0 -> '2s'."""
    value = float(seconds)
    if value <= 0:
        return ''
    if value >= 1:
        return f"{value:g}s"
    denominator = 1 / value
    if abs(denominator - round(denominator)) <= 0.05 * denominator:
        return f"1/{round(denominator)}s"
    return f"{value:.1f}s"


def exif_details(image) -> dict:
    """Camera, lens, capture date and exposure settings of an opened Pillow image.

    Only these fields are read: the GPS block is never touched, so locations
    cannot leak into the generated pages.
    """
    from PIL import ExifTags
    try:
        exif = image.getexif()
        shot = exif.get_ifd(ExifTags.IFD.Exif)
    except Exception:
        return {}
    tags = ExifTags.Base

    def text(tag) -> str:
        value = shot.get(tag, exif.get(tag))
        if isinstance(value, bytes):
            value = value.decode('utf-8', 'ignore')
        return str(value).replace('\x00', '').strip() if value is not None else ''

    def number(tag):
        value = shot.get(tag, exif.get(tag))
        if isinstance(value, (tuple, list)):
            value = value[0] if value else None
        try:
            value = float(value)
        except (TypeError, ValueError, ZeroDivisionError):
            return None
        return value if value > 0 else None

    details = {}
    taken = text(tags.DateTimeOriginal) or text(tags.DateTime)
    try:
        details['date'] = datetime.strptime(taken[:10], '%Y:%m:%d').strftime('%Y-%m-%d')
    except ValueError:
        pass
    make, model = text(tags.Make), text(tags.Model)
    if model and make and make.split()[0].casefold() not in model.casefold():
        model = f'{make} {model}'
    if model or make:
        details['camera'] = model or make
    if text(tags.LensModel):
        details['lens'] = text(tags.LensModel)
    focal, aperture = number(tags.FocalLength), number(tags.FNumber)
    exposure, iso = number(tags.ExposureTime), number(tags.ISOSpeedRatings)
    brief = [part for part in (
        f'{_number(focal)}mm' if focal else '',
        f'f/{_number(aperture)}' if aperture else '',
        format_exposure(exposure) if exposure else '',
    ) if part]
    full = brief + ([f'ISO {round(iso)}'] if iso else [])
    if full:
        # The gallery captions use the brief form; the photo viewer shows ISO as well.
        details['settings'] = ' · '.join(full)
        details['settings_brief'] = ' · '.join(brief)
    return details


def collect_photos(photo_dir: Path, settings: dict) -> list[dict]:
    """Scan photos (also subfolders), ignoring metadata for missing files.

    Dates come from metadata or the YYYY-MM-DD- prefix of a filename; sorting
    never depends on Git checkout modification times.
    """
    if not photo_dir.is_dir():
        return []
    metadata = {
        str(item.get('file', '')).replace('\\', '/'): item
        for item in settings.get('photos', [])
        if isinstance(item, dict) and item.get('file')
    }
    files = sorted(
        (p for p in photo_dir.rglob('*')
         if p.is_file() and not p.is_symlink() and p.suffix.lower() in ALLOWED_EXTENSIONS
         and not any(part.startswith('.') for part in p.relative_to(photo_dir).parts)),
        key=lambda p: p.relative_to(photo_dir).as_posix().casefold()
    )
    result = []
    for photo in files:
        rel = photo.relative_to(photo_dir).as_posix()
        info = metadata.get(rel, {})
        from_filename = re.match(r'^(\d{4})[-_](\d{2})[-_](\d{2})[-_]', photo.name)
        guessed = '-'.join(from_filename.groups()) if from_filename else ''
        sort_date, date_label = parse_date(info.get('date', guessed))
        orientation = str(info.get('orientation', 'landscape')).lower()
        if orientation not in ALLOWED_ORIENTATIONS:
            orientation = 'landscape'
        title = str(info.get('title') or ('' if is_camera_filename(photo.stem) else fallback_title(photo.stem)))
        album = str(info.get('album') or 'Moments')
        # The demo- prefix makes AI-generated sample photographs unmistakable.
        is_demo = photo.name.lower().startswith('demo-')
        result.append({
            'file': rel,
            'url': 'photos/' + quote(rel, safe='/'),
            'title': title,
            'alt': str(info.get('alt') or title),
            'location': str(info.get('location', '')),
            'date': sort_date,
            'date_label': date_label,
            'album': album,
            'orientation': orientation,
            'demo': is_demo,
        })
    result.sort(key=lambda p: (p['date'], p['file'].casefold()), reverse=True)
    return result


def render_photo_variants(photo_dir: Path, output_dir: Path, photos: list[dict]) -> list[dict]:
    """Generate light WebP thumbnails and large lightbox images from originals.

    Keep the original files intact; detect real dimensions after applying camera
    EXIF orientation. The two image sizes preserve the same uncropped frame.
    """
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise RuntimeError("Pillow is needed to generate gallery previews: pip install Pillow") from exc

    output_dir = Path(output_dir)
    photo_dir = Path(photo_dir)
    thumbs = output_dir / "photo-thumbs"
    displays = output_dir / "photo-display"
    thumbs.mkdir(parents=True, exist_ok=True)
    displays.mkdir(parents=True, exist_ok=True)
    optimized = []

    for photo in photos:
        source = photo_dir / photo["file"]
        with source.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()[:20]
        thumb_path = thumbs / (digest + ".webp")
        display_path = displays / (digest + ".webp")
        try:
            with Image.open(source) as raw:
                details = exif_details(raw)
                image = ImageOps.exif_transpose(raw)
                width, height = image.size
                if not width or not height:
                    raise ValueError("invalid dimensions")
                if image.mode not in ("RGB", "RGBA"):
                    has_alpha = "A" in image.getbands() or "transparency" in image.info
                    image = image.convert("RGBA" if has_alpha else "RGB")
                # Resize in stages to avoid holding several huge originals in RAM.
                image.thumbnail((2200, 2200), Image.Resampling.LANCZOS)
                image.save(display_path, "WEBP", quality=83, method=4)
                image.thumbnail((900, 900), Image.Resampling.LANCZOS)
                image.save(thumb_path, "WEBP", quality=76, method=4)
        except Exception as exc:
            raise ValueError(f"Could not optimize photograph {photo['file']}: {exc}") from exc

        if height > width:
            orientation = "portrait"
        elif width / height >= 1.7:
            orientation = "wide"
        elif abs(width - height) / max(width, height) < 0.08:
            orientation = "square"
        else:
            orientation = "landscape"
        # A date from data/photography.json or the filename wins over the camera clock.
        date, date_label = photo["date"], photo["date_label"]
        if not date and details.get("date"):
            date, date_label = parse_date(details["date"])
        optimized.append({
            **photo,
            "thumb_url": "assets/photo-thumbs/" + thumb_path.name,
            "display_url": "assets/photo-display/" + display_path.name,
            "width": width,
            "height": height,
            "orientation": orientation,
            "date": date,
            "date_label": date_label,
            "camera": details.get("camera", ""),
            "lens": details.get("lens", ""),
            "settings": details.get("settings", ""),
            "settings_brief": details.get("settings_brief", ""),
        })
    optimized.sort(key=lambda p: (p["date"], p["file"].casefold()), reverse=True)
    return optimized
