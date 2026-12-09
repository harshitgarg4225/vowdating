"""Wedding services: what each one asks, and how a request moves.

    asked ("new")  ->  price sent ("quoted")  ->  booked  ->  done          ("closed" at any point)

Every question is answered by tapping. The team replies with a price. The person pays VOW by UPI, the team
marks it paid, and it shows as booked on the member's page. Someone who is not a member asks the same way
and hears back on WhatsApp, with no page to watch.

To add a service: one row in choices.SERVICES, its questions in ASK, and an icon in templates/_services.html.
"""
import json
from datetime import date

from . import choices, i18n, track
from .config import settings
from .models import VasEnquiry, Vendor, now
from .services import ledger, whatsapp

# what each service asks: (field name, the question, the answers, may they pick several)
ASK = {
    "match_enquiry": [("check", "What should we confirm?", ["Work", "Education", "Family", "Where they live"], True)],
    "kundli_matching": [("times", "Do you know both birth times?", ["Yes, both", "Only mine", "Neither"], False)],
    "pandit_booking": [("ceremony", "Which ceremony?", ["Roka", "Sagai", "Wedding", "Griha pravesh", "Something else"], False),
                       ("language", "In which language?", ["Hindi", "Punjabi", "Sanskrit, explained", "English", "Another"], False)],
    "musical_pheras": [("guests", "How many guests?", ["Under 100", "100 to 300", "Over 300"], False)],
    "live_singers": [("occasion", "For which evening?", ["Sangeet", "Cocktail", "Reception", "Something else"], False),
                     ("act", "What size of act?", ["Solo", "Duo", "Full band"], False)],
    "sufi": [("occasion", "For which evening?", ["Mehfil", "Sangeet", "After-party", "Something else"], False)],
}
WHEN = ["This month", "In 1 to 3 months", "In 3 to 6 months", "Later than that", "Not fixed yet"]
EVENT = {"pandit_booking", "musical_pheras", "live_singers", "sufi"}        # these happen on a day, in a city
ABOUT = {"match_enquiry", "kundli_matching"}                               # these are about one particular person
VENDOR_SERVICE = {"pandit": "pandit_booking", "musical_pheras": "musical_pheras", "live_singer": "live_singers", "sufi": "sufi",
                  "kundli": "kundli_matching"}
SERVICE_VENDOR = {service: category for category, service in VENDOR_SERVICE.items()}

STAGES = [("new", "Asked"), ("quoted", "Price sent"), ("booked", "Booked"), ("done", "Done")]
WORDS = dict(STAGES, contacted="In touch", closed="Closed")
OPEN = ("new", "contacted", "quoted", "booked")


def link_for(e) -> str:
    """Where a member watches this request; "" for someone who asked without a profile."""
    return f"{settings.public_url}/me/{e.profile.token}/services" if e.profile else ""


def stage(e) -> int:
    """How far along a request is: 0 asked, 1 price sent, 2 booked, 3 done."""
    return {"quoted": 1, "booked": 2, "done": 3}.get(e.status, 0)


def read(form, key: str) -> tuple:
    """The tapped answers for one service. -> ({question: answer}, {field name: what is wrong})."""
    answers, errors = {}, {}
    for name, question, options, many in ASK.get(key, []):
        picked = [v for v in form.getlist(name) if v in options]
        if not picked:
            errors[name] = "Tap one." if not many else "Tap at least one."
        else:
            answers[question] = ", ".join(picked) if many else picked[0]
    return answers, errors


def read_day(form) -> tuple:
    """An exact day typed as three boxes, if they gave one. -> (iso date or "", error or "")."""
    d, m, y = ((form.get(f"event_date_{part}") or "").strip() for part in "dmy")
    if not (d or m or y):
        return "", ""
    try:
        day = date(int(y), int(m), int(d))
    except ValueError:
        return "", "Enter a real date: day, month and the full year. Or leave it empty."
    if day < track.today():
        return "", "That day has passed."
    return day.isoformat(), ""


def answers(e) -> dict:
    try:
        return json.loads(e.options or "{}")
    except ValueError:
        return {}


def summary(e) -> str:
    """What was asked for, in a line and in the reader's language: the tapped answers, then when and where."""
    parts = [i18n.listed(str(a)) for a in answers(e).values()]
    if e.event_date:
        try:
            parts.append(i18n.day(date.fromisoformat(e.event_date)))
        except ValueError:
            parts.append(e.event_date)
    elif e.event_when:
        parts.append(i18n.gettext(e.event_when))
    if e.city and e.service in EVENT:
        parts.append(e.city)
    return "; ".join(parts)


def prices(db) -> dict:
    """{service key: the lowest "from" price among real, listed vendors}. A service with none shows no price."""
    out = {}
    for v in db.query(Vendor).filter(Vendor.active.is_(True), Vendor.is_demo.is_(False), Vendor.price_from_inr.isnot(None)):
        key = VENDOR_SERVICE.get(v.category)
        if key and v.price_from_inr > 0:
            out[key] = min(out.get(key, v.price_from_inr), v.price_from_inr)
    return out


def create(db, key: str, *, partner_id=None, profile=None, about=None, vendor=None, name="", number="", city="", when="", day="",
           details="", options=None) -> VasEnquiry:
    e = VasEnquiry(service=key, vendor_id=vendor.id if vendor else None, partner_id=partner_id,
                   profile_id=profile.id if profile else None, about_id=about.id if about else None,
                   name=(profile.full_name if profile else name)[:120], whatsapp=profile.whatsapp if profile else number,
                   city=city[:80], event_when=when[:30], event_date=day[:20], details=details[:2000],
                   options=json.dumps(options or {}, ensure_ascii=False), told="new")
    db.add(e)
    db.commit()
    track.hit(db, "service")
    who = profile.code if profile else e.name
    whatsapp.ops_alert(db, f"Service request: {choices.SERVICE_LABEL[key]} from {who}. Open Service enquiries.")
    return e


def quote(db, e, amount: int, note: str = "", link: str = "") -> bool:
    """The team sends a price. The person is told on WhatsApp, and a member sees it on their page."""
    if e.status not in ("new", "contacted", "quoted") or amount <= 0:
        return False
    e.quote_inr, e.quote_note, e.status, e.decided_at = amount, note.strip()[:300], "quoted", now()
    db.commit()
    whatsapp.send_event(db, "service_quote", e.whatsapp, [(e.name or "there").split()[0], choices.SERVICE_LABEL.get(e.service, e.service),
                                                         f"Rs {amount:,}", link], name=e.name)
    return True


def book(db, e, user_id=None, method: str = "UPI"):
    """The money is in: record the payment as VOW's own sale and show the request as booked."""
    if e.status != "quoted" or not e.quote_inr:
        return None
    payment = ledger.record_sale(db, partner_id=None, profile_id=e.profile_id, plan_kind="service", amount_inr=e.quote_inr,
                                 method=method, reference=e.reference or "", note=choices.SERVICE_LABEL.get(e.service, e.service),
                                 user_id=user_id)
    e.status, e.payment_id, e.decided_at = "booked", payment.id, now()
    db.commit()
    track.hit(db, "service_paid")
    whatsapp.send_event(db, "service_booked", e.whatsapp, [(e.name or "there").split()[0], choices.SERVICE_LABEL.get(e.service, e.service)],
                        name=e.name)
    return payment
