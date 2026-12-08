"""A member's private page (/me/<token>): today's picks without names, and what to do next.
The link itself is the login, so it is long, random and never shown to anyone else."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from ..db import get_db
from ..models import IntroRequest, Pick, Profile, now
from ..onboarding import completeness, next_more
from ..security import current_user
from ..services import photos as photo_store
from ..services import whatsapp
from ..tenancy import resolve_brand
from .. import prefs
from ..ui import flash, render

router = APIRouter(include_in_schema=False)


def route(method: str, path: str):
    def deco(fn):
        add = router.get if method == "GET" else router.post
        add(path)(fn)
        add("/p/{slug}" + path)(fn)
        return fn
    return deco


def find(db, token):
    m = db.query(Profile).filter(Profile.token == token).first()
    if not m:
        raise HTTPException(404, "This link is not right. Open the one we sent you on WhatsApp.")
    return m


@router.get("/media/{signed}")
def media(signed: str, db=Depends(get_db)):
    found = photo_store.open_signed(db, signed)
    if not found:
        raise HTTPException(404)
    body, is_path = found
    headers = {"Cache-Control": "private, max-age=3600", "X-Robots-Tag": "noindex"}
    return FileResponse(body, media_type="image/jpeg", headers=headers) if is_path else \
        Response(body, media_type="image/jpeg", headers=headers)


@route("GET", "/me/{token}")
def home(request: Request, token: str, slug: str | None = None, welcome: int = 0, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    brand = resolve_brand(request, db, slug or (m.partner.slug if m.partner and m.partner.status == "active" else None), user)
    request.session["me"] = m.token
    m.last_seen_at = now()
    db.commit()
    today_picks = []
    if m.status != "paused":
        from agents import recommender
        today_picks, _ = recommender.make_picks(db, m)
    earlier = db.query(Pick).filter(Pick.viewer_id == m.id, Pick.action == "", ~Pick.id.in_([p.id for p in today_picks] or [0])) \
        .order_by(Pick.id.desc()).limit(10).all()
    return render(request, "me.html", brand=brand, bare=True, m=m, picks=today_picks, earlier=earlier, welcome=welcome,
                  percent=completeness(m), todo=next_more(m, request.session.get("skipped") or ()),
                  wants=[prefs.describe(c) for c in prefs.load(m) if prefs.is_set(c)],
                  invited=db.query(Profile).filter(Profile.referred_by == m.code).count())


@route("POST", "/me/{token}/pick/{pick_id}")
async def act(request: Request, token: str, pick_id: int, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    pick = db.get(Pick, pick_id)
    action = (await request.form()).get("action")
    if not pick or pick.viewer_id != m.id or action not in ("interested", "pass"):
        raise HTTPException(404)
    pick.action, pick.acted_at = action, now()
    db.commit()
    cand = pick.candidate
    back = RedirectResponse(request.url.path.rsplit("/pick/", 1)[0], status_code=303)
    if action == "pass":
        return back
    mutual = db.query(Pick).filter(Pick.viewer_id == cand.id, Pick.candidate_id == m.id, Pick.action == "interested").first()
    if not mutual:
        flash(request, "Noted. If they say yes too, we introduce you both.")
        return back
    already = db.query(IntroRequest).filter(IntroRequest.profile_id.in_((m.id, cand.id)),
                                            IntroRequest.requester_code.in_((m.code, cand.code))).first()
    if not already:
        db.add(IntroRequest(profile_id=cand.id, partner_id=cand.partner_id, requester_name=m.full_name,
                            requester_whatsapp=m.whatsapp, requester_code=m.code, status="approved",
                            message="Both said interested in their daily picks."))
        db.commit()
        for person in (m, cand):
            whatsapp.send_event(db, "mutual_interest", person.whatsapp, [person.full_name.split()[0]], name=person.full_name)
        whatsapp.ops_alert(db, f"Mutual interest: {m.code} and {cand.code}. Introduce them.")
    flash(request, "They said yes too. We will introduce you both on WhatsApp.")
    return back


@route("POST", "/me/{token}/resume")
def resume(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    if m.status == "paused":
        m.status = "new"          # back into your review queue rather than straight onto the map
        db.commit()
        flash(request, "Welcome back. Your profile is with the team again.")
    return RedirectResponse(request.url.path.rsplit("/resume", 1)[0], status_code=303)
