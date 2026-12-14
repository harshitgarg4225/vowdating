"""A member's private pages (/me/<token>). The link itself is the login, so it is long, random and never
shown to anyone else.

  /me/<token>            today: the question of the day and the morning's picks
  /me/<token>/explore    the scroll: everyone who fits, best first
  /me/<token>/map        the same people as pins; tap one to open that profile
  /me/<token>/you        their own profile, their allowance, and everything they can change
  /me/<token>/invite     their link, and which friends have joined
  /me/<token>/upgrade    plans on sale, and how to pay for the one they asked for

Picks, scroll and map all draw on one allowance (app/membership.py). When it is used up the member sees
two doors: a plan, or a friend.
"""
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, Response
from markupsafe import Markup
from sqlalchemy import func

from .. import choices, daily, geo, i18n, membership, prefs, track, visible
from ..config import settings
from ..db import get_db
from ..models import BOTH_SAID_YES, IntroRequest, Pick, PlanRequest, Profile, VasEnquiry, now
from ..onboarding import completeness, next_more
from ..security import current_user
from ..services import photos as photo_store
from ..services import google, qr, whatsapp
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
        raise HTTPException(404, "This link is not right. Open the one we sent you on WhatsApp, or ask for it again at /signin.")
    return m


def brand_for(request, db, slug, m, user):
    return resolve_brand(request, db, slug or (m.partner.slug if m.partner and m.partner.status == "active" else None), user)


def up(request, marker: str, to: str = ""):
    """Back to this member's page: everything before `marker` in the address, plus `to`."""
    return RedirectResponse(request.url.path.rsplit(marker, 1)[0] + to, status_code=303)


def seen_now(request, db, m):
    """They opened one of their pages. Also keeps their language: the one they picked on this phone is saved on the
    profile (messages to them use it), and a phone with no choice yet reads in the language the profile already has."""
    request.session["me"] = m.token
    m.last_seen_at = now()
    picked = request.query_params.get("lang") or request.cookies.get(i18n.COOKIE) or ""
    if picked in i18n.CODES:
        if m.lang != picked:
            m.lang = picked
    elif m.lang in i18n.CODES and m.lang != i18n.current():
        i18n.use(m.lang)
        request.state.remember_lang = m.lang
    db.commit()


def waiting_for(db, m) -> int:
    """People who fit this member and have not been shown to them yet."""
    from agents import recommender
    return recommender.waiting(db, m)


def still_shown(db, m, picks) -> list:
    """The picks to draw. A person whose matchmaker has since taken them off the app is left out (app/visible.py),
    unless they said yes to this member, or they are a client of this member's own matchmaker who put them here."""
    off = {pk.id for pk in picks if pk.candidate and not visible.on_app(pk.candidate)}
    if not off:
        return list(picks)
    fans = {v for (v,) in db.query(Pick.viewer_id).filter(Pick.candidate_id == m.id, Pick.action == "interested")}
    return [pk for pk in picks if pk.id not in off or pk.candidate_id in fans
            or (pk.source == "broker" and m.partner_id and pk.candidate.partner_id == m.partner_id)]


def question_state(db, m) -> dict:
    key, text, options = daily.question()
    mine = daily.mine(m)
    return dict(text=text, options=options, mine=mine, results=daily.results(db, key) if mine else [],
                votes=daily.votes(db, key), streak=daily.streak(m))


def shared_map(m, picks) -> dict:
    """{pick id: [(question, the answer both gave)]} for the "you both said" line on a card."""
    return {pk.id: daily.shared(m, pk.candidate)[:2] for pk in picks}


def yeses(db, m) -> tuple:
    """Everyone this member said yes to. -> (both, waiting): `both` is [(pick, introduced?)] for the people who
    said yes back, newest first; `waiting` is how many have not answered yet."""
    mine = db.query(Pick).filter(Pick.viewer_id == m.id, Pick.action == "interested").order_by(Pick.acted_at.desc()).all()
    back = {v for (v,) in db.query(Pick.viewer_id).filter(Pick.candidate_id == m.id, Pick.action == "interested")}
    both = [pk for pk in mine if pk.candidate_id in back and pk.candidate and pk.candidate.status in ("new", "active", "paused")]
    codes = {pk.candidate.code: pk.candidate_id for pk in both}
    done = set()
    if both:
        for r in db.query(IntroRequest).filter(IntroRequest.status == "connected"):
            if r.profile_id == m.id and r.requester_code in codes:
                done.add(codes[r.requester_code])
            elif r.requester_code == m.code and r.profile_id in codes.values():
                done.add(r.profile_id)
    return [(pk, pk.candidate_id in done) for pk in both], sum(1 for pk in mine if pk.candidate_id not in back)


def news(db, m, a) -> list:
    """Things that changed since they last looked, each said once: someone said yes back, a friend's join opened
    more, a plan started, or a wedding service they asked for has a price or is booked."""
    out = []
    here = ("/p/" + m.partner.slug if m.partner and m.partner.status == "active" else "") + "/me/" + m.token
    for pk, _ in yeses(db, m)[0]:
        if not pk.matched_told:                                  # they were the first to say yes; the other has now said it too
            out.append(Markup(i18n.gettext('Someone you said yes to has said yes too. <a href="%(url)s">See who</a>')) % {"url": f"{here}/match/{pk.id}"})
            pk.matched_told = True
    told = m.friends_seen or 0
    if a["friends"] > told:
        opened = (a["friends"] - told) * a["per"]
        out.append(i18n._("A friend joined through your link and added a photo. You can now see %(n)s more people.", n=opened))
        m.friends_seen = a["friends"]
    for req in db.query(PlanRequest).filter(PlanRequest.profile_id == m.id, PlanRequest.status == "paid", PlanRequest.told.isnot(True)):
        label = choices.PLAN_LABEL.get(req.plan_kind, req.plan_kind)
        out.append(i18n._("Payment received. You can now see %(n)s more people.", n=req.quantity) if req.plan_kind == "per_profile"
                   else i18n._("Payment received. Your %(plan)s plan runs until %(day)s.", plan=i18n._(label).lower(), day=f"{m.plan_until:%d %b %Y}"))
        req.told = True
    for e in db.query(VasEnquiry).filter(VasEnquiry.profile_id == m.id, VasEnquiry.status.in_(("quoted", "booked"))):
        if (e.told or "") != e.status:                           # a wedding service they asked for has moved on
            words = "the price is in" if e.status == "quoted" else "payment received, and it is booked"
            out.append(Markup('%s: %s. <a href="%s/services#r%d">See it</a>') % (choices.SERVICE_LABEL.get(e.service, "Your request"),
                                                                                   words, here, e.id))
            e.told = e.status
    if out:
        db.commit()
    return out


def invite_link(brand, m) -> str:
    return f"{settings.public_url}{brand.base}/start?ref={m.code}"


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
        today_picks = still_shown(db, m, today_picks)
    a = membership.allowance(db, m)
    waiting = waiting_for(db, m)
    wall = not a["unlimited"] and not a["left"] and waiting > 0
    if wall and not today_picks:
        track.hit(db, "gate")
    earlier = db.query(Pick).filter(Pick.viewer_id == m.id, Pick.action == "", func.coalesce(Pick.source, "pick") == "pick",
                                    ~Pick.id.in_([p.id for p in today_picks] or [0])).order_by(Pick.id.desc()).limit(10).all()
    earlier = still_shown(db, m, earlier)
    # people who said interested in this member and are still waiting for an answer
    fans = {v for (v,) in db.query(Pick.viewer_id).filter(Pick.candidate_id == m.id, Pick.action == "interested")}
    decided = {c for (c,) in db.query(Pick.candidate_id).filter(Pick.viewer_id == m.id, Pick.action != "")}
    told = news(db, m, a)                                        # before the list below, so a new yes is marked as told
    both, unanswered = yeses(db, m)
    # people their matchmaker chose to show them: with photos, and outside the count of their own picks
    shown = db.query(Pick).filter(Pick.viewer_id == m.id, Pick.source == "broker", Pick.action == "").order_by(Pick.id.desc()).all()
    shown = still_shown(db, m, shown)
    return render(request, "me.html", brand=brand, bare=True, m=m, picks=today_picks, earlier=earlier, shown=shown, welcome=welcome,
                  google=google.here(request),
                  q=question_state(db, m), a=a, waiting=waiting, wall=wall, news=told, fans=len(fans - decided),
                  both=both, unanswered=unanswered,
                  regions=bool(prefs.regions(m)), has_plans=bool(membership.plans_for(db, m)),
                  same=shared_map(m, today_picks + earlier + shown), today=track.today(), tab="today")


@route("POST", "/me/{token}/pick/{pick_id}")
async def act(request: Request, token: str, pick_id: int, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    pick = db.get(Pick, pick_id)
    action = (await request.form()).get("action")
    if not pick or pick.viewer_id != m.id or action not in ("interested", "pass"):
        raise HTTPException(404)
    if not still_shown(db, m, [pick]):                # their matchmaker took them off the app while this page was open
        return up(request, "/pick/", "")
    pick.action, pick.acted_at = action, now()
    db.commit()
    cand = pick.candidate
    back = up(request, "/pick/", {"scroll": "/explore", "map": "/map"}.get(pick.source, ""))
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
        mine, theirs = membership.seller(m), membership.seller(cand)       # the matchmaker who looks after each, if one does
        db.add(IntroRequest(profile_id=cand.id, partner_id=cand.partner_id, from_partner_id=mine.id if mine else None,
                            requester_name=m.full_name, requester_whatsapp=m.whatsapp, requester_code=m.code, status="approved",
                            message=BOTH_SAID_YES))
        db.commit()
        track.hit(db, "mutual")
        pick.matched_told = True                                 # this member sees the match page now; the other is told on theirs
        db.commit()
        for person in (m, cand):
            whatsapp.send_event(db, "mutual_interest", person.whatsapp, [person.first_name], name=person.full_name)
        # each matchmaker is told once, with who is on the other side: the other matchmaker, or VOW for someone who joined alone
        told = set()
        for bureau, client, other in ((mine, m, theirs), (theirs, cand, mine)):
            if bureau and bureau.id not in told:
                told.add(bureau.id)
                whatsapp.send_event(db, "broker_match", bureau.whatsapp, [bureau.contact_name or bureau.brand_name, client.code,
                                                                          other.brand_name if other else "VOW"], name=bureau.contact_name)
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
    place = {"scroll": ("/explore", i18n.N_("Back to the list")), "map": ("/map", i18n.N_("Back to the map"))}.get(
        pick.source, ("", i18n.N_("Back to today")))
    return render(request, "match.html", brand=brand_for(request, db, slug, m, user), bare=True, m=m, cand=cand, pick_id=pick.id, pk=pick,
                  same=daily.shared(m, cand)[:3], back=request.url.path.rsplit("/match/", 1)[0] + place[0], back_label=place[1])


# ---------------------------------------------------------------- the question of the day (app/daily.py)
@route("POST", "/me/{token}/answer")
async def answer(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    if daily.answer(db, m, (await request.form()).get("choice") or ""):
        track.hit(db, "answered")
    return up(request, "/answer", "#today")


# ---------------------------------------------------------------- the scroll: everyone who fits, as far as the allowance goes
@route("GET", "/me/{token}/explore")
def explore(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    from agents import recommender
    m = find(db, token)
    brand = brand_for(request, db, slug, m, user)
    seen_now(request, db, m)
    cards = db.query(Pick).filter(Pick.viewer_id == m.id, Pick.source.in_(("scroll", "map")), Pick.action == "").order_by(Pick.id).all()
    cards = still_shown(db, m, cards)
    if not cards and m.status != "paused":
        cards = recommender.scroll_more(db, m, SCROLL_PAGE)
    a = membership.allowance(db, m)
    waiting = waiting_for(db, m)
    if not cards and not a["left"] and waiting:
        track.hit(db, "gate")
    return render(request, "explore.html", brand=brand, bare=True, m=m, cards=cards, a=a, waiting=waiting, news=news(db, m, a),
                  same=shared_map(m, cards), has_regions=bool(prefs.regions(m)), has_plans=bool(membership.plans_for(db, m)),
                  page=SCROLL_PAGE, tab="scroll")


@route("POST", "/me/{token}/explore/more")
def explore_more(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    from agents import recommender
    m = find(db, token)
    new = recommender.scroll_more(db, m, SCROLL_PAGE) if m.status != "paused" else []
    if not new and not membership.allowance(db, m)["left"]:
        track.hit(db, "gate")
    return up(request, "/more", f"#pick-{new[0].id}" if new else "#more")


# ---------------------------------------------------------------- the map: the same people as pins
def fitting_pins(db, m) -> list:
    """Pins this member may see on their own map: people who fit and are still unseen (inside their circles,
    or outside them), plus people already opened. Only what a stranger may know: age, field of work, rough
    area. Never a name."""
    from agents import recommender
    out = []
    if m.status == "paused":
        return out
    for c in recommender.candidates(db, m, anywhere=True):
        if c.lat is not None and c.show_on_map:
            out.append({"code": c.code, "lat": c.lat, "lng": c.lng, "who": c.gender, "age": c.age, "field": c.work_field,
                        "area": c.current_city.split(",")[0], "verified": c.income_status == "verified",
                        "state": "new" if prefs.in_regions(m, c) is not False else "far"})
    for pk in still_shown(db, m, db.query(Pick).filter(Pick.viewer_id == m.id).all()):
        c = pk.candidate
        if c and c.lat is not None and c.show_on_map and c.status == "active":
            out.append({"code": c.code, "lat": c.lat, "lng": c.lng, "who": c.gender, "age": c.age, "field": c.work_field,
                        "area": c.current_city.split(",")[0], "verified": c.income_status == "verified",
                        "state": pk.action or "open", "pick": pk.id})
    return out


@route("GET", "/me/{token}/map")
def member_map(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    brand = brand_for(request, db, slug, m, user)
    seen_now(request, db, m)
    a = membership.allowance(db, m)
    pins = fitting_pins(db, m)
    return render(request, "member_map.html", brand=brand, bare=True, m=m, a=a, pins=pins,
                  fresh=sum(1 for p in pins if p["state"] == "new"), regions=prefs.regions(m), max_regions=prefs.MAX_REGIONS,
                  city_points=geo.city_points(), has_plans=bool(membership.plans_for(db, m)), tab="map")


@route("POST", "/me/{token}/map/regions")
async def member_map_regions(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    """Circles changed on the member's own map: save them, and the pins follow."""
    m = find(db, token)
    form = await request.form()
    m.pref_regions = json.dumps([] if form.get("anywhere") else prefs.clean_regions(form.get("regions") or ""))
    db.commit()
    return up(request, "/regions")


@route("POST", "/me/{token}/open/{code}")
def open_pin(request: Request, token: str, code: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    from agents import recommender
    m = find(db, token)
    cand = db.query(Profile).filter(Profile.code == code.upper(), Profile.status == "active").first()
    pick = recommender.open_one(db, m, cand) if cand and m.status != "paused" else None
    if not pick:
        if cand and not membership.allowance(db, m)["left"]:
            track.hit(db, "gate")
            return up(request, "/open/", "/upgrade")
        return up(request, "/open/", "/map")
    return up(request, "/open/", f"/profile/{pick.id}")


@route("GET", "/me/{token}/profile/{pick_id}")
def one_profile(request: Request, token: str, pick_id: int, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    """One person the member has been shown, on a page of their own (where a pin leads)."""
    m = find(db, token)
    pick = db.get(Pick, pick_id)
    if not pick or pick.viewer_id != m.id:
        raise HTTPException(404)
    if not still_shown(db, m, [pick]):                # an old link to someone whose matchmaker has since taken them off the app
        return up(request, "/profile/", "")
    back = {"scroll": ("/explore", i18n.N_("Back to the list")), "map": ("/map", i18n.N_("Back to the map"))}.get(
        pick.source, ("", i18n.N_("Back to today")))
    return render(request, "profile_one.html", brand=brand_for(request, db, slug, m, user), bare=True, m=m, pk=pick,
                  same=daily.shared(m, pick.candidate)[:2], back=back, tab="map" if pick.source == "map" else "")


# ---------------------------------------------------------------- you: profile, allowance, and what can be changed
@route("GET", "/me/{token}/you")
def you(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    brand = brand_for(request, db, slug, m, user)
    seen_now(request, db, m)
    a = membership.allowance(db, m)
    return render(request, "you.html", brand=brand, bare=True, m=m, a=a, percent=completeness(m), news=news(db, m, a),
                  todo=next_more(m, request.session.get("skipped") or ()),
                  wants=[prefs.describe(c) for c in prefs.load(m) if prefs.is_set(c)],
                  regions=[prefs.describe_region(r) for r in prefs.regions(m)], has_plans=bool(membership.plans_for(db, m)),
                  open_request=db.query(PlanRequest).filter(PlanRequest.profile_id == m.id, PlanRequest.status == "new").first(),
                  requests=db.query(VasEnquiry).filter(VasEnquiry.profile_id == m.id,
                                                       VasEnquiry.status.in_(("new", "contacted", "quoted", "booked"))).count(),
                  google=google.here(request), tab="you")


# ---------------------------------------------------------------- invite: their link, and which friends have joined
@route("GET", "/me/{token}/invite")
def invite(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    brand = brand_for(request, db, slug, m, user)
    seen_now(request, db, m)
    a = membership.allowance(db, m)
    friends = db.query(Profile).filter(Profile.referred_by == m.code, Profile.is_demo.is_(False)).order_by(Profile.id).all()
    link = invite_link(brand, m)
    return render(request, "invite.html", brand=brand, bare=True, m=m, a=a, link=link, code=qr.svg(link, 5), news=news(db, m, a),
                  friends=[dict(joined=f.created_at, done=bool(f.photos)) for f in friends],
                  pitch=i18n._("I am on %(brand)s to find someone serious about marriage. People are picked for me, no biodata PDFs. Join here: %(link)s",
                               brand=brand.name, link=link), tab="you")


# ---------------------------------------------------------------- upgrade: ask for a plan, pay the seller, they switch it on
def upgrade_view(request, db, brand, m, status=200, error=""):
    a = membership.allowance(db, m)
    req = db.query(PlanRequest).filter(PlanRequest.profile_id == m.id, PlanRequest.status == "new").order_by(PlanRequest.id.desc()).first()
    vpa, payee = membership.pay_to(db, m)
    pay = None
    if req and vpa:
        link = membership.upi_link(vpa, payee, req.amount_inr, f"{brand.name} {m.code}")
        pay = dict(vpa=vpa, payee=payee, link=link, code=qr.svg(link, 5))
    return render(request, "upgrade.html", status_code=status, brand=brand, bare=True, m=m, a=a, req=req, pay=pay, payee=payee,
                  plans=membership.plans_for(db, m), gives=membership.gives, error=error,
                  waiting=waiting_for(db, m), news=news(db, m, a), tab="you")


@route("GET", "/me/{token}/upgrade")
def upgrade(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    seen_now(request, db, m)
    return upgrade_view(request, db, brand_for(request, db, slug, m, user), m)


@route("POST", "/me/{token}/upgrade")
async def upgrade_ask(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    form = await request.form()
    quantity = int(form.get("quantity")) if str(form.get("quantity") or "").isdigit() else 1
    if not membership.ask(db, m, form.get("plan") or "", quantity):
        return upgrade_view(request, db, brand_for(request, db, slug, m, user), m, 422, "Pick one of the plans below.")
    return up(request, "/upgrade", "/upgrade#pay")


@route("POST", "/me/{token}/upgrade/{rid}")
async def upgrade_update(request: Request, token: str, rid: int, slug: str | None = None, db=Depends(get_db),
                         user=Depends(current_user)):
    """The member adds the UPI reference after paying, or drops the request."""
    m = find(db, token)
    req = db.get(PlanRequest, rid)
    if not req or req.profile_id != m.id or req.status != "new":
        raise HTTPException(404)
    form = await request.form()
    if form.get("cancel"):
        req.status, req.decided_at = "cancelled", now()
    else:
        req.reference = (form.get("reference") or "").strip()[:80]
        flash(request, "Thank you. Your plan starts as soon as the payment is confirmed.")
    db.commit()
    return up(request, f"/upgrade/{rid}", "/upgrade#pay")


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
