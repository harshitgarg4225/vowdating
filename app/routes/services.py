"""Wedding services, for a visitor and for a member (app/vas.py has the catalogue and the steps).

  /services                     the six services, as tiles
  /services/<key>               ask for one: two or three taps, then a name and a number
  /me/<token>/services          the same tiles, with the member's own requests and where each stands
  /me/<token>/services/<key>    ask for one: nothing to type, we know who they are

Every page also exists under /p/<slug> on a partner's site.
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import choices, i18n, membership, throttle, vas
from ..choices import F
from ..db import get_db
from ..models import Pick, Profile, VasEnquiry, Vendor, now
from ..security import current_user
from ..services import qr, rates, whatsapp
from ..tenancy import resolve_brand
from ..ui import flash, render
from .member import brand_for, find, news, seen_now

router = APIRouter(include_in_schema=False)
CATALOGUE = {key: dict(key=key, title=title, line=line, more=more) for key, title, line, more in choices.SERVICES}
# the few things that are typed, drawn by the same controls as every other form
FIELDS = dict(city=F("city", "In which city?", placeholder="Type the city", ui="city", suggest="cities", top=choices.TOP_CITIES),
              details=F("details", "Anything else we should know?", "textarea", maxlength=2000, help="Only if you like."),
              name=F("name", "Your name", required=True, maxlength=120),
              whatsapp=F("whatsapp", "WhatsApp number", "tel", required=True, ui="phone", help="Our reply comes here. We share it with nobody."))


def route(method: str, path: str):
    def deco(fn):
        add = router.get if method == "GET" else router.post
        add(path)(fn)
        add("/p/{slug}" + path)(fn)
        return fn
    return deco


def service(key: str) -> dict:
    if key not in CATALOGUE:
        raise HTTPException(404, "We do not offer that service.")
    return CATALOGUE[key]


def people_for(db, m) -> list:
    """The people a member can ask about: those they said interested to, newest first. No names, as on every card."""
    picks = db.query(Pick).filter(Pick.viewer_id == m.id, Pick.action == "interested").order_by(Pick.acted_at.desc()).limit(8).all()
    return [(pk.id, f"{i18n.gettext(pk.candidate.gender)}, {pk.candidate.age}, {pk.candidate.current_city.split(',')[0]}") for pk in picks]


def ask_page(request, db, brand, key, *, m=None, values=None, errors=None, vendor=None, about="", status=200):
    s = service(key)
    here = f"{brand.base}/me/{m.token}" if m else ""
    values = values or ({"city": m.current_city} if m else {})
    return render(request, "service_ask.html", status_code=status, brand=brand, bare=bool(m), m=m, here=here, s=s,
                  ask=vas.ASK[key], when=vas.WHEN, is_event=key in vas.EVENT, people=people_for(db, m) if m and key in vas.ABOUT else [],
                  about=str(about or ""), values=values, errors=errors or {}, vendor=vendor, price=vas.prices(db).get(key),
                  f=FIELDS, tab="you")


async def take(request, db, brand, key, m=None):
    """Read one request off the form. -> (the saved enquiry, None) or (None, the page to show again)."""
    service(key)
    form = await request.form()
    options, errors = vas.read(form, key)
    values = {k: (form.get(k) or "").strip() for k in ("name", "whatsapp", "city", "when", "details", "about", "vendor_id")}
    values.update({name: form.getlist(name) for name, _, _, _ in vas.ASK[key]})
    values["event_date"] = {part: (form.get(f"event_date_{part}") or "").strip() for part in "dmy"}
    day, when, about = "", "", None
    if key in vas.EVENT:
        day, wrong = vas.read_day(form)
        if wrong:
            errors["event_date"] = wrong
        when = values["when"] if values["when"] in vas.WHEN else ""
        if not day and not when:
            errors["when"] = "Tap one, or give the exact day."
        if len(values["city"]) < 2:
            errors["city"] = "Tell us the city."
    number = None
    if m:
        if key in vas.ABOUT and values["about"].isdigit():
            pick = db.get(Pick, int(values["about"]))
            about = pick.candidate if pick and pick.viewer_id == m.id and pick.action == "interested" else None
        if key in vas.ABOUT and not about and values["about"] != "other":
            errors["about"] = "Tap who it is about."
    else:
        number = whatsapp.normalise(values["whatsapp"])
        if len(values["name"]) < 2:
            errors["name"] = "Tell us your name."
        if not number:
            errors["whatsapp"] = "Enter a 10-digit Indian mobile number."
    vendor = db.get(Vendor, int(values["vendor_id"])) if values["vendor_id"].isdigit() else None
    vendor = vendor if vendor and vendor.active and vas.VENDOR_SERVICE.get(vendor.category) == key else None
    if not errors and not m and not throttle.allow("service:" + throttle.who(request), 10, 3600):
        errors["name"] = "That is a lot of requests from one place. Try again in an hour."
    if errors:
        return None, ask_page(request, db, brand, key, m=m, values=values, errors=errors, vendor=vendor, about=values["about"], status=422)
    partner = brand.partner or (m.partner if m else None)
    e = vas.create(db, key, partner_id=partner.id if partner else None, profile=m, about=about, vendor=vendor, name=values["name"],
                   number=number or "", city=values["city"], when=when, day=day, details=values["details"], options=options)
    return e, None


# ---------------------------------------------------------------- a visitor
@route("GET", "/services")
def services(request: Request, slug: str | None = None, vendor: int | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand = resolve_brand(request, db, slug, user)
    v = db.get(Vendor, vendor) if vendor else None
    if v and v.active and v.category in vas.VENDOR_SERVICE:                  # a pin on the map: straight to asking about them
        return RedirectResponse(f"{brand.base}/services/{vas.VENDOR_SERVICE[v.category]}?vendor={v.id}", status_code=303)
    token = request.session.get("me")
    if token and db.query(Profile.id).filter(Profile.token == token).first():  # a member on this phone: their own version
        return RedirectResponse(f"{brand.base}/me/{token}/services", status_code=303)
    return render(request, "services.html", brand=brand, m=None, here="", items=list(CATALOGUE.values()), prices=vas.prices(db),
                  mine=[])


@route("GET", "/services/{key}")
def service_ask(request: Request, key: str, slug: str | None = None, vendor: int | None = None, db=Depends(get_db),
                user=Depends(current_user)):
    brand = resolve_brand(request, db, slug, user)
    v = db.get(Vendor, vendor) if vendor else None
    v = v if v and v.active and vas.VENDOR_SERVICE.get(v.category) == key else None
    return ask_page(request, db, brand, key, vendor=v, values={"city": v.city} if v else None)


@route("POST", "/services/{key}")
async def service_send(request: Request, key: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand = resolve_brand(request, db, slug, user)
    e, again = await take(request, db, brand, key)
    if again:
        return again
    return render(request, "message.html", brand=brand, title="Request sent.",
                  body=i18n._("We will message you on WhatsApp with options and a price for %(service)s.", service=i18n._(CATALOGUE[key]["title"]).lower()),
                  note="Nothing is booked or charged until you say yes to a price.")


# ---------------------------------------------------------------- a member
def pay_block(db, brand, m, e):
    """How to pay VOW for a quoted request: the UPI id, a link a phone opens, and a code to scan. None if no UPI id is set."""
    vpa, payee = rates.text(db, "upi_id"), rates.text(db, "upi_name") or "VOW"
    if not vpa:
        return None
    link = membership.upi_link(vpa, payee, e.quote_inr, f"{brand.name} {m.code} S{e.id}")
    return dict(vpa=vpa, payee=payee, link=link, code=qr.svg(link, 5))


@route("GET", "/me/{token}/services")
def my_services(request: Request, token: str, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    m = find(db, token)
    brand = brand_for(request, db, slug, m, user)
    seen_now(request, db, m)
    mine = db.query(VasEnquiry).filter(VasEnquiry.profile_id == m.id, VasEnquiry.status != "closed").order_by(VasEnquiry.id.desc()).all()
    cards = [dict(e=e, s=CATALOGUE.get(e.service) or dict(key=e.service, title=e.service), summary=vas.summary(e), stage=vas.stage(e),
                  pay=pay_block(db, brand, m, e) if e.status == "quoted" and e.quote_inr else None,
                  about=f"{i18n.gettext(e.about.gender)}, {e.about.age}, {e.about.current_city.split(',')[0]}" if e.about else "") for e in mine]
    return render(request, "services.html", brand=brand, bare=True, m=m, here=f"{brand.base}/me/{m.token}", items=list(CATALOGUE.values()),
                  prices=vas.prices(db), mine=cards, stages=[label for _, label in vas.STAGES],
                  news=news(db, m, membership.allowance(db, m)), tab="you")


@route("GET", "/me/{token}/services/{key}")
def my_service_ask(request: Request, token: str, key: str, about: str = "", slug: str | None = None, db=Depends(get_db),
                   user=Depends(current_user)):
    m = find(db, token)
    seen_now(request, db, m)
    return ask_page(request, db, brand_for(request, db, slug, m, user), key, m=m, about=about)


@route("POST", "/me/{token}/services/{key}")
async def my_service_send(request: Request, token: str, key: str, slug: str | None = None, db=Depends(get_db),
                          user=Depends(current_user)):
    m = find(db, token)
    brand = brand_for(request, db, slug, m, user)
    e, again = await take(request, db, brand, key, m=m)
    if again:
        return again
    flash(request, i18n._("Sent. We will message you on WhatsApp with options and a price for %(service)s. It will also show here.",
                          service=i18n._(CATALOGUE[key]["title"]).lower()))
    return RedirectResponse(f"{brand.base}/me/{m.token}/services#r{e.id}", status_code=303)


@route("POST", "/me/{token}/services/r/{eid}")
async def my_service_update(request: Request, token: str, eid: int, slug: str | None = None, db=Depends(get_db),
                            user=Depends(current_user)):
    """The member says they have paid (with the UPI reference), or drops the request."""
    m = find(db, token)
    brand = brand_for(request, db, slug, m, user)
    e = db.get(VasEnquiry, eid)
    if not e or e.profile_id != m.id or e.status not in ("new", "contacted", "quoted"):
        raise HTTPException(404)
    form = await request.form()
    if form.get("cancel"):
        e.status, e.decided_at = "closed", now()
        flash(request, "Dropped. Nothing was charged.")
    else:
        e.reference = (form.get("reference") or "").strip()[:80]
        whatsapp.ops_alert(db, f"{m.code} says they have paid for {CATALOGUE.get(e.service, {}).get('title', e.service)}. "
                               "Check and mark it paid under Service enquiries.")
        flash(request, "Thank you. It shows as booked as soon as the payment is confirmed.")
    db.commit()
    return RedirectResponse(f"{brand.base}/me/{m.token}/services" + ("" if form.get("cancel") else f"#r{eid}"), status_code=303)

