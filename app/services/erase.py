"""Deleting a person for good, when they ask.

Their photos, documents and biodata file are removed from disk; their answers, preferences, picks and messages
are wiped; and every personal column is emptied. The row itself stays, with only its code, so sales and counts
that point at it still add up. Their private link stops working. This cannot be undone, so only a person on
the team runs it.
"""
import os

from sqlalchemy import or_

from ..models import Biodata, IncomeDocument, IntroRequest, Match, Pick, Profile, VasEnquiry, WhatsAppMessage, new_token, now
from . import photos as photo_store

KEEP = {"id", "code", "partner_id", "created_by", "source", "is_demo", "created_at", "consent_at"}


def _remove(path):
    try:
        if path and os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass


def erase(db, p) -> str:
    """-> a line saying what was removed."""
    shots, number, code = len(p.photos), p.whatsapp, p.code
    for ph in list(p.photos):
        p.photos.remove(ph)
        photo_store.delete_photo(db, ph)
    files = db.query(IncomeDocument).filter(IncomeDocument.profile_id == p.id).all() + db.query(Biodata).filter(Biodata.profile_id == p.id).all()
    for f in files:
        _remove(f.stored_path)
        db.delete(f)
    for a in list(p.answers):
        db.delete(a)
    # what other people's pages and the team's lists still hold about them
    db.query(Pick).filter(or_(Pick.viewer_id == p.id, Pick.candidate_id == p.id)).delete(synchronize_session=False)
    db.query(Match).filter(or_(Match.a_id == p.id, Match.b_id == p.id)).delete(synchronize_session=False)
    db.query(IntroRequest).filter(IntroRequest.requester_code == code).update(
        {"requester_name": "", "requester_whatsapp": "", "message": ""}, synchronize_session=False)
    db.query(VasEnquiry).filter(VasEnquiry.profile_id == p.id).update({"name": "", "whatsapp": "", "details": ""}, synchronize_session=False)
    if number:
        db.query(WhatsAppMessage).filter(WhatsAppMessage.number == number).update({"number": "", "body": "", "raw": ""},
                                                                                 synchronize_session=False)
    for col in Profile.__table__.columns:
        if col.name not in KEEP:
            kind = col.type.python_type
            setattr(p, col.name, "" if kind is str else False if kind is bool else None)
    p.full_name, p.status, p.token, p.income_status = "Deleted member", "deleted", new_token(), "unverified"
    p.extra_profiles = p.friends_seen = p.wa_fails = 0
    p.delete_asked_at = now()
    db.commit()
    db.expire_all()
    return f"Erased {code}: {shots} photos, {len(files)} files, and every answer, pick and message."
