"""Pages anyone can open: landing, map pins, profile form, intro requests, services, partner sign-up.
Every page also exists under /p/<slug> for a partner's white-label site."""
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import choices, daily, geo, prefs, throttle, track, visible
from ..dash import theirs
from ..db import get_db
from ..forms import parse_pin, parse_profile
from ..models import IntroRequest, Partner, Plan, Profile, User, Vendor, now
from ..security import current_user, hash_password
from ..seed import ensure_plans
from ..services import google, rates, storage, whatsapp
from ..tenancy import RESERVED, resolve_brand, slugify
from ..ui import flash, render

router = APIRouter()


def settings_credit():
    from ..config import settings
    return settings.partner_credit_limit_inr


def route(method: str, path: str):
    """Register a handler for both the VOW site and the /p/<slug> white-label site."""
    def deco(fn):
        add = router.get if method == "GET" else router.post
        add(path, include_in_schema=False)(fn)
        add("/p/{slug}" + ("" if path == "/" else path), include_in_schema=False)(fn)
        return fn
    return deco


def _plans(db, brand):
    q = db.query(Plan).filter(Plan.active.is_(True), Plan.price_inr.isnot(None))
    q = q.filter(Plan.partner_id == brand.partner.id) if brand.partner else q.filter(Plan.partner_id.is_(None))
    order = [k for k, _ in choices.PLAN_KINDS]
    return sorted(q.filter(Plan.kind.in_(order)).all(), key=lambda p: order.index(p.kind))


@route("GET", "/")
def landing(request: Request, slug: str | None = None, ref: str = "", db=Depends(get_db), user=Depends(current_user)):
    brand = resolve_brand(request, db, slug, user)
    if ref:
        request.session["ref"] = ref.upper()[:8]
    agent = (request.headers.get("user-agent") or "").lower()
    if not any(word in agent for word in ("bot", "crawl", "spider", "preview", "monitor")):
        track.hit(db, "visit")
    real = db.query(Profile).filter(Profile.is_demo.is_(False), Profile.status == "active")
    stats = {"members": real.count(),
             "verified": real.filter(Profile.income_status == "verified").count(),
             "intros": db.query(IntroRequest).filter(IntroRequest.status == "connected").count()}
    has_demo = db.query(Profile).filter(Profile.is_demo.is_(True)).count() > 0
    key, text, options = daily.question()
    return render(request, "landing.html", brand=brand, plans=_plans(db, brand), stats=stats, has_demo=has_demo,
                  top_cities=city_counts(db)[:12], poll=dict(text=text, options=options, votes=daily.votes(db, key)),
                  city_points=geo.city_points(), max_regions=prefs.MAX_REGIONS, free_scroll=rates.get(db, "free_scroll"), pack_size=rates.get(db, "pack_size"),
                  per_friend=rates.get(db, "scroll_per_referral"), share=rates.get(db, "platform_share_pct"),
                  price=rates.get(db, "unlock_price_inr"))


@route("POST", "/poll")
async def poll_hold(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    """A visitor taps an answer to today's question. Keep it, and take them into joining; the answer
    is saved to their profile the moment it exists."""
    brand = resolve_brand(request, db, slug, user)
    key, _, options = daily.question()
    choice = (await request.form()).get("choice") or ""
    if choice in options:
        request.session["poll"] = [key, choice]
    return RedirectResponse(brand.base + "/start", status_code=303)


@route("POST", "/regions/hold")
async def regions_hold(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    """A visitor drew circles on the public map. Keep them for the profile they are about to make."""
    brand = resolve_brand(request, db, slug, user)
    circles = prefs.clean_regions((await request.form()).get("regions") or "")
    if circles:
        request.session["regions"] = circles
    return RedirectResponse(brand.base + "/start", status_code=303)


def city_counts(db):
    """[(city, how many active members)] for the city pages, biggest first."""
    counts = {}
    for (city,) in db.query(Profile.current_city).filter(Profile.status == "active", Profile.is_demo.is_(False), visible.ON_APP):
        name = city.split(",")[0].strip().title()
        if name:
            counts[name] = counts.get(name, 0) + 1
    return sorted(counts.items(), key=lambda t: -t[1])


@router.get("/singles/{city}", include_in_schema=False)
def city_page(request: Request, city: str, db=Depends(get_db)):
    """A page per city, so a search for "matchmaking in Patiala" can land here."""
    name = city.replace("-", " ").strip().title()
    people = [p for p in db.query(Profile).filter(Profile.status == "active", Profile.is_demo.is_(False), visible.ON_APP)
              if p.current_city.split(",")[0].strip().title() == name]
    if not people:
        raise HTTPException(404, "Nobody from this city yet. Be the first.")
    return render(request, "city.html", brand=resolve_brand(request, db), city=name, people=people[:60], total=len(people))


@router.get("/sitemap.xml", include_in_schema=False)
def sitemap(db=Depends(get_db)):
    from fastapi.responses import Response
    from ..config import settings
    paths = ["/", "/start", "/services", "/partners", "/privacy"] + [f"/singles/{c.lower().replace(' ', '-')}" for c, _ in city_counts(db)]
    body = "".join(f"<url><loc>{settings.public_url}{p}</loc></url>" for p in paths)
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>',
                    media_type="application/xml")


@router.get("/robots.txt", include_in_schema=False)
def robots():
    from fastapi.responses import PlainTextResponse
    from ..config import settings
    return PlainTextResponse(f"User-agent: *\nDisallow: /me/\nDisallow: /admin\nDisallow: /partner/\nDisallow: /media/\nSitemap: {settings.public_url}/sitemap.xml\n")


@router.get("/api/pins")
def pins(db=Depends(get_db)):
    """Only what is safe to show a stranger: no names, numbers, employers or exact places. Nobody whose matchmaker
    keeps them off the app has a pin."""
    out = []
    singles = db.query(Profile).filter(Profile.status == "active", Profile.show_on_map.is_(True), Profile.lat.isnot(None), visible.ON_APP)
    for p in singles:
        out.append({"t": "single", "code": p.code, "lat": p.lat, "lng": p.lng, "who": p.gender, "age": p.age,
                    "field": p.work_field, "area": p.current_city.split(",")[0], "verified": p.income_status == "verified",
                    "demo": p.is_demo})
    for v in db.query(Vendor).filter(Vendor.active.is_(True), Vendor.lat.isnot(None)):
        out.append({"t": "service", "id": v.id, "lat": v.lat, "lng": v.lng, "name": v.name,
                    "kind": choices.VENDOR_LABEL.get(v.category, v.category), "area": v.city,
                    "from": v.price_from_inr, "demo": v.is_demo})
    return JSONResponse({"pins": out})


@route("GET", "/join")
def join_form(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    """The long form is gone from the public site; old links land on the one-question-at-a-time flow."""
    return RedirectResponse(resolve_brand(request, db, slug, user).base + "/start", status_code=303)


async def create_profile(db, form, *, partner_id=None, user_id=None, source="web"):
    """The matchmaker's add-client form (the long form is gone from the public site), so what it says is about "them".
    -> (profile, None) on success or (None, (values, errors)) to show the form again."""
    values, errors = parse_profile(form, [theirs(f) for f in choices.PROFILE_FIELDS])
    if not form.get("consent"):
        errors["consent"] = "Tick the box to confirm this client has agreed."
    if errors:
        return None, (values, errors)
    p = Profile(**values, partner_id=partner_id, created_by=user_id, source=source, consent_at=now(),
                show_on_map=bool(form.get("show_on_map")), publish=visible.clean(form.get("publish")) if partner_id else "")
    db.add(p)
    db.flush()
    lat, lng = parse_pin(form)
    p.lat, p.lng = geo.pin_for(p.current_city, lat, lng, salt=p.code)
    try:
        saved = [await storage.save_income_doc(db, p, form.get("doc_" + kind), kind) for kind, _ in choices.DOC_KINDS]
    except ValueError as exc:
        db.rollback()
        return None, (values, {"docs": str(exc)})
    if any(saved):
        p.income_status = "pending"
    db.commit()
    from ..config import settings
    whatsapp.send_event(db, "profile_received", p.whatsapp, [p.first_name, p.code, f"{settings.public_url}/me/{p.token}"],
                        name=p.full_name)
    whatsapp.ops_alert(db, f"New profile {p.code} from {p.current_city} ({source})")
    return p, None


@route("GET", "/intro/{code}")
def intro_form(request: Request, code: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand = resolve_brand(request, db, slug, user)
    p = db.query(Profile).filter(Profile.code == code.upper(), Profile.status == "active", visible.ON_APP).first()
    if not p:
        raise HTTPException(404, "This profile is not available.")
    return render(request, "intro.html", brand=brand, p=p, errors={}, values={})


@route("POST", "/intro/{code}")
async def intro_submit(request: Request, code: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand = resolve_brand(request, db, slug, user)
    p = db.query(Profile).filter(Profile.code == code.upper(), Profile.status == "active", visible.ON_APP).first()
    if not p:
        raise HTTPException(404, "This profile is not available.")
    form = await request.form()
    values = {k: (form.get(k) or "").strip() for k in ("name", "whatsapp", "my_code", "message")}
    errors = {}
    number = whatsapp.normalise(values["whatsapp"])
    if len(values["name"]) < 2:
        errors["name"] = "Tell us your name."
    if not number:
        errors["whatsapp"] = "Enter a 10-digit Indian mobile number."
    if not errors and not throttle.allow("intro:" + throttle.who(request), 10, 3600):
        errors["name"] = "That is a lot of requests from one place. Try again in an hour."
    if errors:
        return render(request, "intro.html", status_code=422, brand=brand, p=p, errors=errors, values=values)
    db.add(IntroRequest(profile_id=p.id, partner_id=p.partner_id, requester_name=values["name"][:120],
                        requester_whatsapp=number, requester_code=values["my_code"][:8].upper(),
                        message=values["message"][:1000]))
    db.commit()
    whatsapp.send_event(db, "intro_request", number, [values["name"].split()[0], p.code], name=values["name"])
    whatsapp.ops_alert(db, f"Intro request for {p.code} from {values['name']}")
    return render(request, "message.html", brand=brand, title="Request sent.",
                  body="We will ask them first. If they say yes, we connect you both on WhatsApp.",
                  note="We never share your number until both of you agree.")


@router.get("/api/cities.json", include_in_schema=False)
def cities():
    """Every place name we can put on the map, for the suggestions under a city box. The same for everyone, so
    browsers keep it for a day."""
    return JSONResponse(geo.names(), headers={"Cache-Control": "public, max-age=86400"})


def partner_terms(db):
    return dict(share=rates.get(db, "platform_share_pct"), price=rates.get(db, "unlock_price_inr"))


def applying_with_google(request, db) -> dict:
    """A matchmaker who came to the application through Google: {sub, email, name}, or {}. Their login is opened by
    that Google account from the start, so the form asks for no password."""
    g = request.session.get("g_apply") or {}
    if g.get("sub") and db.query(User.id).filter(User.google_sub == g["sub"]).first():       # it opens a login already
        request.session.pop("g_apply", None)
        return {}
    return g if g.get("sub") and g.get("email") else {}


@router.get("/partners", include_in_schema=False)
def partners_page(request: Request, db=Depends(get_db)):
    g = applying_with_google(request, db)
    return render(request, "partners.html", brand=resolve_brand(request, db), errors={}, g=g, google=google.here(request),
                  values={"contact_name": g.get("name") or ""} if g else {}, **partner_terms(db))


@router.post("/partners", include_in_schema=False)
async def partners_apply(request: Request, db=Depends(get_db)):
    brand = resolve_brand(request, db)
    form = await request.form()
    values = {k: (form.get(k) or "").strip() for k in ("brand_name", "contact_name", "whatsapp", "email", "city")}
    password = form.get("password") or ""
    errors = {}
    g = applying_with_google(request, db)
    if g:
        values["email"] = g["email"]              # the address Google vouches for, whatever the form sent
    slug = slugify(values["brand_name"])
    number = whatsapp.normalise(values["whatsapp"])
    email = values["email"].lower()
    if len(slug) < 3 or slug in RESERVED:
        errors["brand_name"] = "Pick a brand name with at least three letters."
    elif db.query(Partner).filter(Partner.slug == slug).first():
        errors["brand_name"] = "That name is taken. Try a variation."
    if len(values["contact_name"]) < 2:
        errors["contact_name"] = "Tell us your name."
    elif not throttle.allow("apply:" + throttle.who(request), 5, 3600):
        errors["contact_name"] = "That is a lot of applications from one place. Try again in an hour."
    if not number:
        errors["whatsapp"] = "Enter a 10-digit Indian mobile number."
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        errors["email"] = "Enter an email address."
    elif db.query(User).filter(User.email == email).first():
        errors["email"] = "That email already has a login."
    if not g and len(password) < 10:
        errors["password"] = "Use at least 10 characters."
    if errors:
        return render(request, "partners.html", status_code=422, brand=brand, errors=errors, values=values, g=g,
                      google=google.here(request), **partner_terms(db))
    partner = Partner(slug=slug, brand_name=values["brand_name"][:80], contact_name=values["contact_name"][:80],
                      whatsapp=number, email=email, city=values["city"][:80], logo_text=values["brand_name"][:1].upper(),
                      credit_limit_inr=settings_credit())
    db.add(partner)
    db.flush()
    # through Google: that account opens the login and there is no password (an empty hash matches nothing)
    user = User(email=email, password_hash="" if g else hash_password(password), role="partner", partner_id=partner.id,
                google_sub=g.get("sub", ""))
    db.add(user)
    db.commit()
    request.session.pop("g_apply", None)
    ensure_plans(db, partner.id)
    whatsapp.ops_alert(db, f"New partner application: {partner.brand_name} ({partner.city})")
    request.session["uid"] = user.id
    flash(request, "Application received. Set up your brand and plans while we review it.")
    return RedirectResponse("/partner", status_code=303)


@route("GET", "/privacy")
def privacy(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    return render(request, "privacy.html", brand=resolve_brand(request, db, slug, user))
