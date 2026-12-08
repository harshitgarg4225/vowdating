"""Profile photos: up to four, high resolution, stripped of location data, never public.

Each photo is stored twice (full size and a card size). Pages link to them with short-lived
signed URLs, so only someone we chose to show a profile to can load its photos.
"""
import io
import os
import uuid

from itsdangerous import BadSignature, URLSafeTimedSerializer
from PIL import Image, ImageFilter, ImageOps, ImageStat, UnidentifiedImageError

from ..config import settings
from ..models import Photo

SIZES = {"full": (2400, 90), "card": (1000, 84)}
_signer = URLSafeTimedSerializer(settings.secret_key, salt="vow-media")
LINK_LIFE = 60 * 60 * 12


async def save_photo(db, profile, upload):
    """Check and store one uploaded photo. Returns the row, or None when no file was chosen.
    Raises ValueError with a message fit to show the person."""
    name = getattr(upload, "filename", "") or ""
    if not name:
        return None
    if len(profile.photos) >= settings.max_photos:
        raise ValueError(f"You already have {settings.max_photos} photos. Remove one to add another.")
    limit = settings.max_photo_mb * 1024 * 1024
    data = await upload.read(limit + 1)
    if not data:
        return None
    if len(data) > limit:
        raise ValueError(f"{name} is larger than {settings.max_photo_mb} MB.")
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ("JPEG", "PNG", "WEBP", "MPO"):
            raise ValueError
        img = ImageOps.exif_transpose(img).convert("RGB")      # upright; re-saving below drops EXIF and GPS
    except (UnidentifiedImageError, ValueError, OSError, Image.DecompressionBombError):
        raise ValueError(f"{name} is not a photo we can read. Use a JPG or PNG.") from None
    w, h = img.size
    if min(w, h) < settings.min_photo_px:
        raise ValueError(f"{name} is too small ({w} x {h}). Use the original photo, at least "
                         f"{settings.min_photo_px} pixels on its shorter side, not one saved from a chat.")
    small = img.resize((480, max(1, 480 * h // w))).convert("L")
    sharpness = ImageStat.Stat(small.filter(ImageFilter.FIND_EDGES)).var[0]
    folder = os.path.join(settings.upload_dir, "photos", profile.code)
    os.makedirs(folder, exist_ok=True)
    base = os.path.join(folder, uuid.uuid4().hex)
    for size, (longest, quality) in SIZES.items():
        out = img.copy()
        out.thumbnail((longest, longest))
        out.save(f"{base}_{size}.jpg", "JPEG", quality=quality, optimize=True)
    photo = Photo(profile_id=profile.id, position=len(profile.photos), path=base, width=w, height=h,
                  sharpness=round(sharpness, 1), flag="Looks blurry" if sharpness < 60 else "")
    db.add(photo)
    profile.photos.append(photo)
    return photo


def delete_photo(db, photo):
    for size in SIZES:
        try:
            os.remove(f"{photo.path}_{size}.jpg")
        except OSError:
            pass
    db.delete(photo)


def photo_url(photo, size="card"):
    """A link that works for twelve hours. size: card | full | blur."""
    return "/media/" + _signer.dumps([photo.id, size])


def open_signed(db, token):
    """-> (bytes or path, is_path) for a signed link, or None if it is bad or expired."""
    try:
        photo_id, size = _signer.loads(token, max_age=LINK_LIFE)
    except (BadSignature, ValueError, TypeError):
        return None
    photo = db.get(Photo, photo_id)
    if not photo:
        return None
    if size == "blur":          # a real blur made on the server, so the sharp photo never reaches the browser
        try:
            img = Image.open(f"{photo.path}_card.jpg")
        except OSError:
            return None
        img.thumbnail((40, 40))
        img = img.filter(ImageFilter.GaussianBlur(2.5)).resize((img.width * 12, img.height * 12))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=70)
        return buf.getvalue(), False
    path = f"{photo.path}_{'full' if size == 'full' else 'card'}.jpg"
    return (path, True) if os.path.exists(path) else None
