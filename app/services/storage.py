"""Income proofs and biodata files on disk. On Railway, UPLOAD_DIR points at a volume so files survive deploys."""
import os
import re
import uuid

from ..config import settings
from .. import i18n
from ..i18n import _
from ..models import IncomeDocument

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# detected from the first bytes, not from what the browser claims
SIGNATURES = [(b"%PDF", "application/pdf", ".pdf"), (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
              (b"\x89PNG\r\n\x1a\n", "image/png", ".png")]


def sniff(head: bytes):
    for sig, ctype, ext in SIGNATURES:
        if head.startswith(sig):
            return ctype, ext
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None, None


async def save_income_doc(db, profile, upload, kind: str):
    """Save one uploaded proof. Returns the row, or None when no file was chosen.
    Raises ValueError with a message fit to show the person."""
    if upload is None or not getattr(upload, "filename", ""):
        return None
    limit = settings.max_upload_mb * 1024 * 1024
    data = await upload.read(limit + 1)
    if not data:
        return None
    if len(data) > limit:
        raise ValueError(_("%(file)s is larger than %(mb)s MB.", file=i18n.ltr(upload.filename), mb=settings.max_upload_mb))
    ctype, ext = sniff(data[:16])
    if not ctype:
        raise ValueError(_("%(file)s is not a PDF, JPG, PNG or WebP file.", file=i18n.ltr(upload.filename)))
    folder = os.path.join(settings.upload_dir, "income", profile.code)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, uuid.uuid4().hex + ext)
    with open(path, "wb") as fh:
        fh.write(data)
    doc = IncomeDocument(profile_id=profile.id, kind=kind, stored_path=path, content_type=ctype, size=len(data),
                         filename=re.sub(r"[^\w.\- ]", "_", os.path.basename(upload.filename))[:180])
    db.add(doc)
    return doc


async def save_biodata(upload, partner):
    """Save one uploaded biodata. -> (path, content type, size, clean filename).
    Raises ValueError with a message fit to show the partner."""
    name = re.sub(r"[^\w.\- ]", "_", os.path.basename(getattr(upload, "filename", "") or ""))[:180]
    if not name:
        raise ValueError(_("One of the files had no name."))
    limit = settings.max_upload_mb * 1024 * 1024
    data = await upload.read(limit + 1)
    if not data:
        raise ValueError(_("%(file)s is empty.", file=i18n.ltr(name)))
    if len(data) > limit:
        raise ValueError(_("%(file)s is larger than %(mb)s MB.", file=i18n.ltr(name), mb=settings.max_upload_mb))
    ctype, ext = sniff(data[:16])
    if not ctype and data[:4] == b"PK\x03\x04" and b"word/document.xml" in data:
        ctype, ext = DOCX, ".docx"
    if not ctype:
        raise ValueError(_("%(file)s is not a PDF, a Word (.docx) file, or a JPG, PNG or WebP picture.", file=i18n.ltr(name)))
    folder = os.path.join(settings.upload_dir, "biodata", partner.slug)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, uuid.uuid4().hex + ext)
    with open(path, "wb") as fh:
        fh.write(data)
    return path, ctype, len(data), name
