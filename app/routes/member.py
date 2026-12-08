"""A member's private pages (/me/<token>): today's picks without names, the question of the day,
the free scroll, and what to do next. The link itself is the login, so it is long, random and
never shown to anyone else."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy import func

from .. import daily, prefs, track
from ..db import get_db
from ..models import IntroRequest, Pick, Profile, now
from ..onboarding import completeness, next_more
from ..security import current_user
from ..services import photos as photo_store
from ..services import rates, whatsapp
from ..tenancy import resolve_brand
from ..ui import flash, render

router = APIRouter(include_in_schema=False)
SCROLL_PAGE = 5          # profiles revealed in the scroll at a time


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


def brand_for(request, db, slug, m, user):
    return resolve_brand(request, db, slug or (m.partner.slug if m.partner and m.partner.status == "active" else None), user)


def up(request, marker: str, to: str = ""):
    """Back to this member's page: everything before `marker` in the address, plus `to`."""
    return RedirectResponse(request.url.path.rsplit(marker, 1)[0] + to, status_code=303)


def seen_now(request, db, m):
    request.session["me"] = m.token
    m.last_seen_at = now()
    db.commit()


def scroll_state(db, m) -> dict:
    """Where this member stands in the free scroll."""
    from agents import recommender
    allowed, used, finished, started = recommender.scroll_quota(db, m)
    return dict(allowed=allowed, used=used, left=max(0, allowed - used), friends=finished, waiting=started - finished,
                per=rates.get(db, "scroll_per_referral"), free=rates.get(db, "free_scroll"))


def question_state(db, m) -> dict:
    key, text, options = daily.question()
    mine = daily.mine(m)
    return dict(text=text, options=options, mine=mine, results=daily.results(db, key) if mine else [],
                votes=daily.votes(db, key), streak=daily.streak(m))


def shared_map(m, picks) -> dict:
    """{pick id: [(question, the answer both gave)]} for the "you both said" line on a card."""
    return {pk.id: daily.shared(m, pk.candidate)[:2] for pk in picks}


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
    brand = brand_for(request, db, slug, m, user)
    seen_now(request, db, m)
    track.hit(db, "open")
    today_picks = []
    if m.status != "paused":
        from agents import recommender
        today_picks, _ = recommender.make_picks(db, m)
    earlier = db.query(Pick).filter(Pick.viewer_id == m.id, Pick.action == "", func.coalesce(Pick.source, "pick") == "pick",
                                    ~Pick.id.in_([p.id for p in today_picks] or [0])).order_by(Pick.id.desc()).limit(10).all()
    # people who said interested in this member and are still waiting for an answer
    fans = {v for (v,) in db.query(Pick.viewer_id).filter(Pick.candidate_id == m.id, Pick.action == "interested")}
    decided = {c for (c,) in db.query(Pick.candidate_id).filter(Pick.viewer_id == m.id, Pick.action != "")}
    return render(request, "me.html", brand=brand, bare=True, m=m, picks=today_picks, earlier=earlier, welcome=welcome,
                  percent=completeness(m), todo=next_more(m, request.session.get("skipped") or ()),
                  wants=[prefs.describe(c) for c in prefs.load(m) if prefs.is_set(c)],
                  regions=[prefs.describe_region(r) for r in prefs.regions(m)], q=question_state(db, m),
                  scroll=scroll_state(db, m), fans=len(fans - decided), same=shared_map(m, today_picks + earlier), tab="today")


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
    back = up(request, "/pick/", "/explore" if pick.source == "scroll" else "")
    if action == "pass":
        return back
    track.hit(db, "interested")
    mutual = db.query(Pick).filter(Pick.viewer_id == cand.id, Pick.candidate_id == m.id, Pick.action == "interested").first()
    if not mutual:
        flash(request, "Noted. If they say yes too, we introduce you both.")
        return back
    already = db.query(IntroRequest).filter(IntroRequest.profile_id.in_((m.id, cand.id)),
                                            IntroRequest.requester_code.in_((m.code, cand.code))).first()
    if not already:
        db.add(IntroRequest(profile_id=cand.id, partner_id=cand.partner_id, requester_name=m.full_name,
                            requester_whatsapp=m.whatsapp, requester_code=m.code, status="approved",
                            message="Both said interested."))
        db.commit()
        track.hit(db, "mutual")
        for person in (m, cand):
            whatsapp.send_event(db, "mutual_interest", person.whatsapp, [person.full_name.split()[0]], name=person.full_name)
        whatsapp.ops_alert(db, f"Mutual interest: {m.code} and {cand.code}. Introduce them.")
    return up(request, "/pick/", f"/match/{pick.id}")


@route("GET", "/me/{token}/match/{pick_id}")
def match(request: Request, token: str, pick_id: int, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    """Both said interested. Shown once, straight after the second yes; also reachable again from the link."""
    m = find(db, token)
    pick = db.get(Pick, pick_id)
    if not pick or pick.viewer_id != m.id:
        raise HTTPException(404)
    cand = pick.candidate
    both = pick.action == "interested" and db.query(Pick).filter(
        Pick.viewer_id == cand.id, Pick.candidate_id == m.id, Pick.action == "interested").first()
    if not both:
        return up(request, "/match/")
    from_scroll = pick.source == "scroll"
    return render(request, "match.html", brand=brand_for(request, db, slug, m, user), bare=True, m=m, cand=cand,
                  same=daily.shared(m, cand)[:3], from_scroll=from_scroll,
                  back=request.url.path.rsplit("/match/", 1)[0] + ("/explore" if from_scroll else ""))


# ---------------------------------------------------------------- the question of the day (app/daily.py)
@route("POST", "/me/{token}/answer")
async def answer(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    if daily.answer(db, m, (await request.form()).get("choice") or ""):
        track.hit(db, "answered")
    return up(request, "/answer", "#today")


# ---------------------------------------------------------------- the free scroll: 20 profiles, 20 more per friend who joins
@route("GET", "/me/{token}/explore")
def explore(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    from agents import recommender
    m = find(db, token)
    brand = brand_for(request, db, slug, m, user)
    seen_now(request, db, m)
    cards = db.query(Pick).filter(Pick.viewer_id == m.id, Pick.source == "scroll", Pick.action == "").order_by(Pick.id).all()
    if not cards and m.status != "paused":
        cards = recommender.scroll_more(db, m, SCROLL_PAGE)
    state = scroll_state(db, m)
    waiting = len(recommender.candidates(db, m)) if m.status != "paused" else 0     # people not shown to them yet
    if not cards and not state["left"] and waiting:
        track.hit(db, "gate")
    return render(request, "explore.html", brand=brand, bare=True, m=m, cards=cards, scroll=state, waiting=waiting,
                  same=shared_map(m, cards), has_regions=bool(prefs.regions(m)), page=SCROLL_PAGE, tab="scroll")


@route("POST", "/me/{token}/explore/more")
def explore_more(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    from agents import recommender
    m = find(db, token)
    new = recommender.scroll_more(db, m, SCROLL_PAGE) if m.status != "paused" else []
    if not new and not scroll_state(db, m)["left"]:
        track.hit(db, "gate")
    return up(request, "/more", f"#pick-{new[0].id}" if new else "#more")


# ---------------------------------------------------------------- keeping the profile alive
@route("POST", "/me/{token}/resume")
def resume(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    if m.status == "paused":
        # back to where they were: active if the team had already approved them, otherwise the review queue
        m.status, m.paused_from = (m.paused_from or "new"), ""
        db.commit()
        flash(request, "Welcome back." + ("" if m.status == "active" else " Your profile is with the team again."))
    return up(request, "/resume")


@route("POST", "/me/{token}/number")
async def number(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    """Only offered when three messages in a row failed: the member gives a number that works."""
    m = find(db, token)
    new = whatsapp.normalise((await request.form()).get("whatsapp") or "")
    if not m.wa_unreachable:
        pass
    elif not new:
        flash(request, "Enter a 10-digit Indian mobile number.", "bad")
    elif db.query(Profile.id).filter(Profile.whatsapp == new, Profile.id != m.id, Profile.is_demo.is_(False)).first():
        flash(request, "That number is already on another profile.", "bad")
    else:
        m.whatsapp, m.wa_fails, m.wa_unreachable = new, 0, False
        db.commit()
        flash(request, "Number saved. We can reach you again.")
    return up(request, "/number")
