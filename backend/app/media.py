"""Secure media service (spec section 4).

Upload → validate MIME/size/dimensions → PRIVATE storage (disk in sandbox,
object store in prod via MEDIA_DIR mount) → signed temporary URL → AI →
retention/deletion. Media is never public; every read goes through an
HMAC-signed, expiring URL. States: UPLOADING, PROCESSING, ACTIVE, EXPIRED,
DELETED.
"""
import hashlib
import hmac
import io
import os
import time
from datetime import timedelta
from sqlalchemy.orm import Session
from . import models
from .config import settings

try:
    from PIL import Image
    _HAS_PIL = True
except Exception:                                       # pragma: no cover
    _HAS_PIL = False

_MAGIC = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"RIFF": "image/webp",                              # + WEBP at offset 8
}


def sniff_mime(data: bytes) -> str | None:
    """Content-based MIME detection — never trust the client header alone."""
    for magic, mime in _MAGIC.items():
        if data.startswith(magic):
            if mime == "image/webp" and data[8:12] != b"WEBP":
                continue
            return mime
    return None


def validate_image(data: bytes, claimed_mime: str) -> tuple[str, int, int]:
    """Returns (mime, width, height); raises ValueError when invalid."""
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError("Image too large")
    if len(data) < 64:
        raise ValueError("Image too small or empty")
    mime = sniff_mime(data)
    if mime is None or mime not in settings.ALLOWED_IMAGE_TYPES:
        raise ValueError("Only JPEG/PNG/WebP images are allowed")
    if claimed_mime not in settings.ALLOWED_IMAGE_TYPES:
        raise ValueError("Unsupported content type")
    width = height = 0
    if _HAS_PIL:
        try:
            with Image.open(io.BytesIO(data)) as im:
                width, height = im.size
                if width < 32 or height < 32:
                    raise ValueError("Image dimensions too small")
                if width > 10000 or height > 10000:
                    raise ValueError("Image dimensions too large")
        except ValueError:
            raise
        except Exception:
            raise ValueError("Corrupt or unreadable image")
    return mime, width, height


def store_media(db: Session, owner_id: str, couple_id: str | None,
                data: bytes, claimed_mime: str,
                purpose: str = "SNICK_EVIDENCE",
                encrypted: bool = False,
                expires_in_minutes: int | None = None) -> models.MediaObject:
    if encrypted:
        # E2EE attachments are opaque ciphertext — size check only
        if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
            raise ValueError("Attachment too large")
        mime, width, height = "application/octet-stream", 0, 0
    else:
        mime, width, height = validate_image(data, claimed_mime)
    media = models.MediaObject(
        owner_id=owner_id, couple_id=couple_id, purpose=purpose,
        mime=mime, size_bytes=len(data), width=width, height=height,
        state="PROCESSING", encrypted=encrypted, storage_key="")
    db.add(media)
    db.flush()
    # private storage layout: media_store/<couple-or-user>/<id>
    subdir = couple_id or owner_id
    rel = os.path.join(subdir, media.id)
    abs_dir = os.path.join(settings.MEDIA_DIR, subdir)
    os.makedirs(abs_dir, exist_ok=True)
    with open(os.path.join(settings.MEDIA_DIR, rel), "wb") as f:
        f.write(data)
    media.storage_key = rel
    media.state = "ACTIVE"
    if expires_in_minutes:
        media.expires_at = models.now() + timedelta(minutes=expires_in_minutes)
    elif settings.MEDIA_RETENTION_DAYS:
        media.expires_at = models.now() + timedelta(days=settings.MEDIA_RETENTION_DAYS)
    db.commit()
    return media


def read_media(media: models.MediaObject) -> bytes | None:
    path = os.path.join(settings.MEDIA_DIR, media.storage_key)
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return f.read()


def sign_media_url(media_id: str, ttl: int | None = None) -> str:
    """HMAC-signed, expiring access path for a private media object."""
    exp = int(time.time()) + (ttl or settings.MEDIA_URL_TTL_SECONDS)
    sig = hmac.new(settings.MEDIA_SIGN_SECRET.encode(),
                   f"{media_id}:{exp}".encode(), hashlib.sha256).hexdigest()
    return f"/media/{media_id}?exp={exp}&sig={sig}"


def verify_media_sig(media_id: str, exp: str, sig: str) -> bool:
    try:
        if int(exp) < time.time():
            return False
    except ValueError:
        return False
    expect = hmac.new(settings.MEDIA_SIGN_SECRET.encode(),
                      f"{media_id}:{exp}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expect, sig)


def cleanup_expired_media(db: Session) -> int:
    """Retention worker: mark expired media DELETED and remove bytes."""
    rows = (db.query(models.MediaObject)
            .filter(models.MediaObject.state == "ACTIVE",
                    models.MediaObject.expires_at.isnot(None),
                    models.MediaObject.expires_at < models.now()).all())
    n = 0
    for m in rows:
        path = os.path.join(settings.MEDIA_DIR, m.storage_key)
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
        m.state = "DELETED"
        n += 1
    if n:
        db.commit()
    return n
