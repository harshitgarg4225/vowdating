"""Joining, one question at a time.

  /start            six quick answers (who you are) -> the profile exists
  /start/prefs      up to three things that matter, or one wish in your own words
  /start/regions    where they should live: up to three circles on the map
  /start/photos     up to four high-resolution photos
  /start/map        may we show an anonymous pin?  -> first picks, on /me/<token>
  /start/<key>      every other biodata question, each skippable, whenever they come back

Answers are saved as they are given, so someone who stops halfway is still a usable lead.
"""
import json
import time
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import choices, daily, geo, i18n, prefs, throttle, track
from ..db import get_db
from ..forms import age_error, parse_fields
from ..models import Answer, Photo, Profile, now
from ..onboarding import ESSENTIAL, MORE, STEPS, answered, next_more
from ..security import current_user
from ..services import photos as photo_store
from ..services import google, rates, storage, whatsapp
from ..config import settings
from ..tenancy import resolve_brand
from ..ui import flash, render

router = APIRouter(include_in_schema=False)
ESSENTIAL_KEYS = [s["key"] for s in ESSENTIAL]


def route(method: str, path: str):
    def deco(fn):
        add = router.get if method == "GET" else router.post
        add(path)(fn)
        add("/p/{slug}" + path)(fn)
        return fn
    return deco


def me(request, db):
    token = request.session.get("me")
    return db.query(Profile).filter(Profile.token == token).first() if token else None


def go(brand, path):
    return RedirectResponse(brand.base + path, status_code=303)


def skipped(request):
    return request.session.get("skipped") or []


def next_path(request, m) -> str:
    """Where this member should go next."""
    if not prefs.load(m) and not m.pref_unique:
        return "/start/prefs"
    said_where = any(c["key"] == "city" and prefs.is_set(c) for c in prefs.load(m))
    if not prefs.regions(m) and "regions" not in skipped(request) and not said_where:
        return "/start/regions"          # asked only if "where they live" was not one of their three; the map page has it later
    if not m.photos and "photos" not in skipped(request):
        return "/start/photos"
    step = next_more(m, skipped(request))
    if step:
        return "/start/" + step["key"]
    if m.income_status == "unverified" and not m.documents and "proof" not in skipped(request):
        return "/start/proof"
    return f"/me/{m.token}"


@route("GET", "/start")
def start(request: Request, slug: str | None = None, ref: str = "", new: int = 0, db=Depends(get_db), user=Depends(current_user)):
    brand = resolve_brand(request, db, slug, user)
    if ref:
        request.session["ref"] = ref.upper()[:8]
    m = me(request, db)
    if m and not new:
        return go(brand, f"/me/{m.token}")
    request.session.pop("me", None)
    request.session["wiz"], request.session["skipped"] = {}, []
    track.hit(db, "start")
    return go(brand, "/start/gender")


@route("GET", "/start/next")
def start_next(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    return go(brand, next_path(request, m) if m else "/start")


# ---------------------------------------------------------------- what they want
@route("GET", "/start/prefs")
def prefs_page(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    if not m:
        return go(brand, "/start")
    return render(request, "wiz_prefs.html", brand=brand, bare=True, picked=[c["key"] for c in prefs.load(m)],
                  unique=m.pref_unique or "", error="", criteria=prefs.CRITERIA, progress=62)


@route("POST", "/start/prefs")
async def prefs_save(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    if not m:
        return go(brand, "/start")
    form = await request.form()
    keys = [k for k in form.getlist("criteria") if k in prefs.CRITERIA]
    unique = (form.get("unique") or "").strip()[:400]
    error = ""
    if len(keys) > prefs.MAX_CRITERIA:
        error = "Pick up to three. The fewer you pick, the more each one counts."
    elif not keys and not unique:
        error = "Pick at least one, or tell us in your own words."
    if error:
        return render(request, "wiz_prefs.html", status_code=422, brand=brand, bare=True, picked=keys, unique=unique,
                      error=error, criteria=prefs.CRITERIA, progress=62)
    old = {c["key"]: c for c in prefs.load(m)}
    if not prefs.load(m) and not m.pref_unique:
        track.hit(db, "prefs")
    prefs.save(m, [old.get(k, {"key": k}) for k in keys])
    m.pref_unique = unique
    db.commit()
    return go(brand, "/start/pref/0")


@route("GET", "/start/pref/{i}")
def pref_page(request: Request, i: int, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    if not m:
        return go(brand, "/start")
    items = prefs.load(m)
    if i >= len(items):
        return go(brand, next_path(request, m))
    key = items[i]["key"]
    values = items[i] if prefs.is_set(items[i]) else {**prefs.starting_range(key, m), **items[i]} if key in prefs.RANGES else items[i]
    return render(request, "wiz_step.html", brand=brand, bare=True, step=pref_step(i, len(items), key), values=values, errors={},
                  progress=66 + 4 * i, back="/start/prefs", skip="")


def pref_step(i, of, key, help=True):
    """One preference as a wizard screen: a single list of options is one tap, a range is two thumbs on a track."""
    label, question, fields = prefs.CRITERIA[key]
    return dict(key=f"pref/{i}", title=question, help=i18n._("%(n)s of %(of)s things that matter to you: %(what)s.", n=i + 1, of=of, what=i18n._(label).lower()) if help else "",
                choice=len(fields) == 1 and fields[0]["type"] == "select", pair=prefs.RANGES.get(key), optional=False, fields=fields)


@route("POST", "/start/pref/{i}")
async def pref_save(request: Request, i: int, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    items = prefs.load(m) if m else []
    if not m or i >= len(items):
        return go(brand, "/start")
    key = items[i]["key"]
    label, question, fields = prefs.CRITERIA[key]
    values, errors = parse_fields(await request.form(), fields)
    lo, hi = ("min", "max") if key == "age" else ("min_cm", "max_cm")
    if key in ("age", "height") and values.get(lo) and values.get(hi) and values[lo] > values[hi]:
        errors[hi] = "This should be the larger number."
    if key == "height" and not values.get(lo) and not values.get(hi):
        errors[lo] = "Enter at least one of the two."
    if key == "city" and values.get("mode") == "These cities" and not values.get("cities"):
        errors["cities"] = "Type the cities, separated by commas."
    if errors:
        return render(request, "wiz_step.html", status_code=422, brand=brand, bare=True, step=pref_step(i, len(items), key, help=False),
                      values=values, errors=errors, progress=66 + 4 * i, back="/start/prefs", skip="")
    items[i] = {"key": key, **values}
    prefs.save(m, items)
    db.commit()
    return go(brand, f"/start/pref/{i + 1}")


# ---------------------------------------------------------------- where they should live
def regions_view(request, brand, m, status=200):
    return render(request, "wiz_regions.html", status_code=status, brand=brand, bare=True, m=m, regions=prefs.regions(m),
                  city_points=geo.city_points(), max_regions=prefs.MAX_REGIONS, progress=76,
                  first_run=bool(request.session.get("first_run")))


@route("GET", "/start/regions")
def regions_page(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    return regions_view(request, brand, m) if m else go(brand, "/start")


@route("POST", "/start/regions")
async def regions_save(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    if not m:
        return go(brand, "/start")
    form = await request.form()
    circles = [] if form.get("anywhere") else prefs.clean_regions(form.get("regions") or "")
    m.pref_regions = json.dumps(circles)
    db.commit()
    if not circles:                       # saved with no circles: anywhere is fine, do not ask again this visit
        request.session["skipped"] = list(set(skipped(request)) | {"regions"})
    return go(brand, next_path(request, m))


# ---------------------------------------------------------------- photos, map, proof
def photos_view(request, brand, m, errors=(), status=200):
    return render(request, "wiz_photos.html", status_code=status, brand=brand, bare=True, m=m, errors=list(errors),
                  progress=82, first_run=bool(request.session.get("first_run")))


@route("GET", "/start/photos")
def photos_page(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    return photos_view(request, brand, m) if m else go(brand, "/start")


@route("POST", "/start/photos")
async def photos_save(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    if not m:
        return go(brand, "/start")
    form = await request.form()
    if form.get("remove"):
        ph = db.get(Photo, int(form.get("remove"))) if str(form.get("remove")).isdigit() else None
        if ph and ph.profile_id == m.id:
            m.photos.remove(ph)
            photo_store.delete_photo(db, ph)
            for n, other in enumerate(m.photos):
                other.position = n
            db.commit()
        return go(brand, "/start/photos")
    errors, had = [], len(m.photos)
    for upload in form.getlist("photos"):
        try:
            await photo_store.save_photo(db, m, upload)
        except ValueError as exc:
            errors.append(str(exc))
    db.commit()
    if not had and m.photos:
        track.hit(db, "photo")
        friend = db.query(Profile).filter(Profile.code == m.referred_by).first() if m.referred_by else None
        if friend:          # the friend who invited them gets more profiles this minute, and is told
            whatsapp.send_event(db, "referral_unlocked", friend.whatsapp,
                                [friend.first_name, rates.get(db, "scroll_per_referral"),
                                 f"{settings.public_url}/me/{friend.token}"], name=friend.full_name)
    return photos_view(request, brand, m, errors, 422 if errors else 200)


@route("GET", "/start/map")
def map_page(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    if not m:
        return go(brand, "/start")
    step = dict(key="map", title="May we show you on the map?", choice=True, optional=False,
                help="As a dot with no name: your age, your kind of work and a rough area. No name, no photo, no number.",
                fields=[choices.F("show", "Show me", "select",
                                  options=[i18n.N_("Yes, show my dot"), i18n.N_("No, keep me off the map")])])
    return render(request, "wiz_step.html", brand=brand, bare=True, step=step, values={}, errors={}, progress=94,
                  back="/start/photos", skip="")


@route("POST", "/start/map")
async def map_save(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    if not m:
        return go(brand, "/start")
    m.show_on_map = ((await request.form()).get("show") or "").startswith("Yes")
    db.commit()
    request.session.pop("first_run", None)
    return go(brand, f"/me/{m.token}?welcome=1")


@route("GET", "/start/proof")
def proof_page(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    return render(request, "wiz_proof.html", brand=brand, bare=True, m=m, error="", progress=96) if m else go(brand, "/start")


@route("POST", "/start/proof")
async def proof_save(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    if not m:
        return go(brand, "/start")
    form = await request.form()
    try:
        saved = [await storage.save_income_doc(db, m, form.get("doc_" + kind), kind) for kind, _ in choices.DOC_KINDS]
    except ValueError as exc:
        db.rollback()
        return render(request, "wiz_proof.html", status_code=422, brand=brand, bare=True, m=m, error=str(exc), progress=96)
    if not any(saved):
        return render(request, "wiz_proof.html", status_code=422, brand=brand, bare=True, m=m, progress=96,
                      error="Choose a file, or skip this for now.")
    m.income_status = "pending"
    db.commit()
    flash(request, "Proof received. We will check it and add the verified mark.")
    return go(brand, f"/me/{m.token}")


# ---------------------------------------------------------------- every other question
def create_from_wiz(request, db, brand, wiz):
    """The six essentials are in: make the profile. -> Profile, or None if this number already has one."""
    if db.query(Profile).filter(Profile.whatsapp == wiz["whatsapp"], Profile.is_demo.is_(False)).first():
        return None
    ref = request.session.get("ref") or ""
    if ref and not db.query(Profile.id).filter(Profile.code == ref).first():
        ref = ""
    p = Profile(full_name=wiz["full_name"], gender=wiz["gender"], looking_for=wiz["looking_for"], whatsapp=wiz["whatsapp"],
                dob=date.fromisoformat(wiz["dob"]), current_city=wiz["current_city"], consent_at=now(), source="web",
                partner_id=brand.partner.id if brand.partner else None, referred_by=ref, show_on_map=False, last_seen_at=now())
    # what they did on the home page before joining comes with them: circles drawn on the map, and today's answer
    held = request.session.pop("regions", None)
    if held:
        p.pref_regions = json.dumps(prefs.clean_regions(json.dumps(held)))
    g = request.session.pop("google", None) or {}              # they came in through Google: it opens this profile from now on
    if g.get("at") and time.time() - g["at"] > 30 * 60:        # a sign-in that found nothing, too long ago to be this same sitting
        g = {}
    if g.get("sub") and not db.query(Profile.id).filter(Profile.google_sub == g["sub"]).first():
        p.google_sub, p.email = g["sub"], g.get("email", "")
    poll = request.session.pop("poll", None)
    key, _, options = daily.question()
    if poll and list(poll)[:1] == [key] and poll[1] in options:
        p.answers.append(Answer(qkey=key, choice=poll[1], day=track.today()))
    db.add(p)
    db.flush()
    p.lat, p.lng = geo.pin_for(p.current_city, salt=p.code)
    db.commit()
    track.hit(db, "joined")
    if ref:
        track.hit(db, "referred")
    if p.answers:
        track.hit(db, "answered")
    link = f"{settings.public_url}{brand.base}/me/{p.token}"
    whatsapp.send_event(db, "profile_received", p.whatsapp, [p.first_name, p.code, link], name=p.full_name)
    whatsapp.ops_alert(db, f"New profile {p.code} from {p.current_city}" + (f", invited by {ref}" if ref else ""))
    return p


def step_view(request, brand, step, values, errors, m, status=200):
    count, leave = None, False
    if step["key"] in ESSENTIAL_KEYS:
        n = ESSENTIAL_KEYS.index(step["key"])
        back, progress, skip = ("/start/" + ESSENTIAL_KEYS[n - 1] if n else ""), 6 + n * 9, ""
    else:
        todo = [s for s in MORE if s["when"] is None or s["when"](m)]
        n = [s["key"] for s in todo].index(step["key"]) if step in todo else 0
        back, progress, skip = f"/me/{m.token}", round(100 * n / max(1, len(todo))), f"/start/{step['key']}/skip"
        count, leave = (n + 1, len(todo)), True          # these are optional: say how many there are, and offer the way out
        if request.session.get("edit"):
            back, skip, count, leave = f"/me/{m.token}/details", "", None, False
    first = step["key"] == ESSENTIAL_KEYS[0] and not request.session.get("google")
    return render(request, "wiz_step.html", status_code=status, brand=brand, bare=True, step=step, values=values, errors=errors,
                  progress=progress, back=back, skip=skip, door=first, google=first and google.here(request), count=count, leave=leave)


@route("GET", "/start/{key}/skip")
def step_skip(request: Request, key: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    if not m:
        return go(brand, "/start")
    request.session["skipped"] = list(set(skipped(request)) | {key})
    if key == "photos" and request.session.get("first_run"):
        return go(brand, "/start/map")
    return go(brand, next_path(request, m))


@route("GET", "/start/{key}")
def step_page(request: Request, key: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    step = STEPS.get(key)
    if not step:
        raise HTTPException(404)
    if key in ESSENTIAL_KEYS:
        wiz = request.session.get("wiz") or {}
        missing = next((k for k in ESSENTIAL_KEYS[:ESSENTIAL_KEYS.index(key)] if k not in wiz), None)
        if m:
            return go(brand, next_path(request, m))
        if missing:
            return go(brand, "/start/" + missing)
        return step_view(request, brand, step, wiz, {}, None)
    if not m:
        return go(brand, "/start")
    request.session["edit"] = bool(request.query_params.get("edit"))
    return step_view(request, brand, step, {f["name"]: getattr(m, f["name"]) for f in step["fields"]}, {}, m)


@route("POST", "/start/{key}")
async def step_save(request: Request, key: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand, m = resolve_brand(request, db, slug, user), me(request, db)
    step = STEPS.get(key)
    if not step:
        raise HTTPException(404)
    form = await request.form()
    values, errors = parse_fields(form, step["fields"])
    if key not in ESSENTIAL_KEYS:
        if not m:
            return go(brand, "/start")
        if errors:
            return step_view(request, brand, step, values, errors, m, 422)
        if all(v in (None, "") for v in values.values()) and not answered(m, step):
            # Next with nothing entered is the same as Skip, so an untouched slider never saves a made-up answer
            request.session["skipped"] = list(set(skipped(request)) | {key})
            return go(brand, next_path(request, m))
        for name, value in values.items():
            setattr(m, name, value)
        db.commit()
        if request.session.pop("edit", None):                    # they came to change one answer: back to the list
            return go(brand, f"/me/{m.token}/details")
        return go(brand, next_path(request, m))

    wiz = dict(request.session.get("wiz") or {})
    if key == "whatsapp" and not form.get("consent"):
        errors["consent"] = "Please tick this so we can message you about your matches."
    if key == "dob" and values.get("dob") and age_error(values["dob"], wiz.get("gender")):
        errors["dob"] = age_error(values["dob"], wiz.get("gender"))
    if errors:
        return step_view(request, brand, step, values, errors, None, 422)
    wiz.update({k: v.isoformat() if isinstance(v, date) else v for k, v in values.items()})
    request.session["wiz"] = wiz
    n = ESSENTIAL_KEYS.index(key)
    if n + 1 < len(ESSENTIAL_KEYS):
        return go(brand, "/start/" + ESSENTIAL_KEYS[n + 1])
    if any(k not in wiz for k in ESSENTIAL_KEYS):
        return go(brand, "/start")
    if not throttle.allow("join:" + throttle.who(request), 20, 3600):
        return step_view(request, brand, step, values, {key: "A lot of profiles were just made from this connection. Try again in an hour."},
                         None, 429)
    profile = create_from_wiz(request, db, brand, wiz)
    request.session.pop("wiz", None)
    if not profile:
        existing = db.query(Profile).filter(Profile.whatsapp == wiz["whatsapp"], Profile.is_demo.is_(False)).first()
        whatsapp.send_event(db, "nudge", existing.whatsapp, [existing.first_name, "your profile",
                                                             f"{settings.public_url}/me/{existing.token}"], name=existing.full_name)
        return render(request, "message.html", brand=brand, title="You already have a profile.",
                      body="That WhatsApp number is already with us. We have sent your private link to it; open that to carry on.",
                      note="No message? Write to us and we will send the link again.")
    request.session["me"], request.session["first_run"], request.session["skipped"] = profile.token, True, []
    return go(brand, "/start/prefs")
