"""What a member can do about their own profile and about the people they are shown.

  /me/<token>/details         everything we hold about them, each answer with a Change link
  /me/<token>/report/<pick>   say something is wrong with a profile; the two are never shown to each other again
  /me/<token>/leave           pause for a while, or ask to be deleted (hidden at once; a person on the team erases)
  /me/<token>/app.webmanifest lets "Add to Home screen" open their own page
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import choices, geo, i18n
from ..db import get_db
from ..models import Pick, Report, now
from ..onboarding import ESSENTIAL, MORE, applies
from ..security import current_user
from ..services import whatsapp
from ..tenancy import PAGE as PAGE_COLOUR
from ..ui import flash, render
from .member import brand_for, find, seen_now, up

router = APIRouter(include_in_schema=False)
REASONS = ["Fake or misleading", "Already married or engaged", "Rude or unsafe", "Photos are not theirs", "Something else"]
STEP_OF = {f["name"]: s["key"] for s in MORE for f in s["fields"]}        # which question changes which detail
FIXED = {f["name"] for s in ESSENTIAL for f in s["fields"]} - {"current_city"}


def route(method: str, path: str):
    def deco(fn):
        add = router.get if method == "GET" else router.post
        add(path)(fn)
        add("/p/{slug}" + path)(fn)
        return fn
    return deco


def shown(f, v) -> str:
    """One answer the way its owner reads it."""
    if v in (None, ""):
        return ""
    if f["name"] == "whatsapp":
        return "+" + v
    if f["name"] == "height_cm":
        inches = round(v / 2.54)
        return i18n._("%(ft)s ft %(inch)s in", ft=inches // 12, inch=inches % 12)
    if f["name"] == "annual_income_lpa":
        return i18n._("₹%(lakh)s lakh a year", lakh=f"{v:g}")
    if f["name"] == "dob":
        return v.strftime("%d %b %Y")
    return str(v)


# ---------------------------------------------------------------- their own details
@route("GET", "/me/{token}/details")
def details(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    brand = brand_for(request, db, slug, m, user)
    seen_now(request, db, m)
    request.session.pop("edit", None)
    hidden = {f["name"] for s in MORE if not applies(m, s) for f in s["fields"]}
    sections = [(title, [dict(label=f["label"], value=shown(f, getattr(m, f["name"])), step=STEP_OF.get(f["name"]),
                              fixed=f["name"] in FIXED, city=f["name"] == "current_city")
                         for f in fields if f["name"] not in hidden and f["name"] != "email"])
                for title, fields in choices.PROFILE_SECTIONS]
    return render(request, "details.html", brand=brand, bare=True, m=m, sections=sections, tab="you",
                  city=next(f for f in choices.PROFILE_FIELDS if f["name"] == "current_city"))


@route("POST", "/me/{token}/details")
async def details_save(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    """The one essential a member changes on their own: the city they live in. Their pin moves with it."""
    m = find(db, token)
    city = ((await request.form()).get("current_city") or "").strip()[:80]
    if len(city) < 2:
        flash(request, "Type the city you live in now.", "bad")
    elif city != m.current_city:
        m.current_city = city
        m.lat, m.lng = geo.pin_for(city, salt=m.code)
        db.commit()
        flash(request, i18n._("Saved. You are in %(city)s now, and tomorrow's picks will follow.", city=city))
    return up(request, "/details", "/details")


# ---------------------------------------------------------------- something is wrong with a profile
def own_pick(db, m, pick_id):
    pick = db.get(Pick, pick_id)
    if not pick or pick.viewer_id != m.id:
        raise HTTPException(404)
    return pick


@route("GET", "/me/{token}/report/{pick_id}")
def report_page(request: Request, token: str, pick_id: int, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    pick = own_pick(db, m, pick_id)
    return render(request, "report.html", brand=brand_for(request, db, slug, m, user), bare=True, m=m, pk=pick, reasons=REASONS,
                  error="", tab="")


@route("POST", "/me/{token}/report/{pick_id}")
async def report(request: Request, token: str, pick_id: int, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    pick = own_pick(db, m, pick_id)
    form = await request.form()
    reason = form.get("reason") or ""
    if reason not in REASONS:
        return render(request, "report.html", status_code=422, brand=brand_for(request, db, slug, m, user), bare=True, m=m, pk=pick,
                      reasons=REASONS, error="Tap what is wrong.", tab="")
    if not db.query(Report.id).filter(Report.reporter_id == m.id, Report.profile_id == pick.candidate_id).first():
        db.add(Report(reporter_id=m.id, profile_id=pick.candidate_id, reason=reason, note=(form.get("note") or "").strip()[:1000]))
        whatsapp.ops_alert(db, f"{m.code} reported {pick.candidate.code}: {reason}. Open Reports.")
    if not pick.action:
        pick.action, pick.acted_at = "pass", now()
    db.commit()
    flash(request, "Thank you. You will not be shown each other again, and a person on our team will look at it.")
    return up(request, "/report/", {"scroll": "/explore", "map": "/map"}.get(pick.source, ""))


# ---------------------------------------------------------------- a break, or leaving
@route("GET", "/me/{token}/leave")
def leave_page(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    return render(request, "leave.html", brand=brand_for(request, db, slug, m, user), bare=True, m=m, tab="you")


@route("POST", "/me/{token}/leave")
async def leave(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    what = (await request.form()).get("action")
    if what not in ("pause", "delete", "stay"):
        raise HTTPException(404)
    if what == "stay":                                           # changed their mind before the team erased anything
        m.delete_asked_at = None
        flash(request, "Good to have you. Tap I am still looking on Today to be shown again.")
    else:
        if m.status != "paused":
            m.paused_from, m.status = m.status, "paused"
        if what == "delete":
            m.delete_asked_at, m.show_on_map = now(), False
            whatsapp.ops_alert(db, f"{m.code} asked to be deleted. Open their profile and delete it for good.")
            flash(request, "Your profile is hidden from everyone as of now. A person on our team will erase it for good.")
        else:
            flash(request, "Paused. Nobody is shown your profile and no picks are sent until you come back.")
    db.commit()
    return up(request, "/leave", "/you")


@route("GET", "/me/{token}/app.webmanifest")
def manifest(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    """So "Add to Home screen" puts an icon on the phone that opens this member's own page."""
    m = find(db, token)
    brand = brand_for(request, db, slug, m, user)
    here = f"{brand.base}/me/{m.token}"
    return JSONResponse({"name": brand.name, "short_name": brand.name[:12], "start_url": here, "scope": here, "display": "standalone",
                         "background_color": PAGE_COLOUR, "theme_color": PAGE_COLOUR,
                         "icons": [{"src": f"/static/img/icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png"} for n in (192, 512)]},
                        media_type="application/manifest+json")
