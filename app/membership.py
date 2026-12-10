"""How many profiles a member may be shown, what they see of each, and what lifts the limit.

  free           free_scroll profiles in all (5). Daily picks, the scroll and the map all draw on this one count.
                 A free profile shows details only: its photos stay shut.
  a pack         "the next 5": pack_size profiles at the seller's "Per profile" price each (VOW: 5 for ₹500), with photos
  a friend       scroll_per_referral more, with photos, for each friend who joins through their link and adds a photo
  a plan         6 months or 12 months: everyone, with photos, until it ends (a monthly plan sold earlier runs out the same way)
  their bureau   a matchmaker's client also sees every profile the matchmaker chose to show them (source "broker"), with
                 photos, whatever is left of their own count

A member asks for a pack or a plan on their own page. Whoever sells to them (VOW, or their partner) is paid directly,
usually by UPI, and marks the request paid. That one click records the sale with its split and starts it.
"""
from datetime import timedelta
from urllib.parse import quote

from sqlalchemy import func
from sqlalchemy.orm import object_session

from . import choices, i18n, track
from .models import Pick, Plan, PlanRequest, Profile, now
from .services import ledger, rates, whatsapp
from .ui import templates

PLAN_DAYS = {"monthly": 30, "half_yearly": 182, "yearly": 365}
UNLIMITED = 10 ** 6
OWN = func.coalesce(Pick.source, "pick") != "broker"          # a pick that counts: not one their matchmaker chose to show


def plan_on(p) -> bool:
    return bool(p.plan_kind in PLAN_DAYS and p.plan_until and p.plan_until >= track.today())


def allowance(db, viewer) -> dict:
    """Where this member stands: how many they may see, how many they have, and why."""
    friends = db.query(Profile).filter(Profile.referred_by == viewer.code, Profile.is_demo.is_(False)).all()
    finished = sum(1 for f in friends if f.photos)
    free, per = rates.get(db, "free_scroll"), rates.get(db, "scroll_per_referral")
    used = db.query(Pick).filter(Pick.viewer_id == viewer.id, OWN).count()
    extra = viewer.extra_profiles or 0
    allowed, unlimited = free + per * finished + extra, plan_on(viewer)
    return dict(free=free, per=per, friends=finished, waiting=len(friends) - finished, extra=extra, allowed=allowed, used=used,
                left=UNLIMITED if unlimited else max(0, allowed - used), unlimited=unlimited, pack=pack(db, viewer),
                subs=any(p.kind in PLAN_DAYS for p in plans_for(db, viewer)),
                plan=choices.PLAN_LABEL.get(viewer.plan_kind, "") if unlimited else "", until=viewer.plan_until if unlimited else None)


def locked(db, viewer) -> set:
    """The picks whose photos stay shut for this member: their free ones, for as long as no plan is running. A profile
    they paid for, one a friend's joining opened and one their matchmaker chose to show all come with photos."""
    if plan_on(viewer):
        return set()
    q = db.query(Pick.id).filter(Pick.viewer_id == viewer.id, OWN).order_by(Pick.id).limit(rates.get(db, "free_scroll"))
    return {pid for (pid,) in q}


def shut(viewer, pick) -> bool:
    """Are this person's photos kept from the member? Asked by a template for each card, so the answer for the whole
    page is worked out once and kept on the member."""
    ids = getattr(viewer, "_shut", None)
    if ids is None:
        ids = viewer._shut = locked(object_session(viewer), viewer)
    return pick.id in ids


templates.env.globals.update(shut=shut)


def pack(db, profile) -> dict | None:
    """The next few profiles this member can buy, and what they cost: {"n": 5, "price": 500}. None when their seller
    has not priced "Per profile"."""
    plan = next((p for p in plans_for(db, profile) if p.kind == "per_profile"), None)
    n = rates.get(db, "pack_size")
    return dict(n=n, price=plan.price_inr * n) if plan else None


def seller(profile):
    """The partner who sells to this member, or None when it is VOW."""
    return profile.partner if profile.partner and profile.partner.status == "active" else None


def plans_for(db, profile) -> list:
    """The priced plans this member can ask for, in the usual order."""
    owner = seller(profile)
    q = db.query(Plan).filter(Plan.active.is_(True), Plan.price_inr.isnot(None), Plan.price_inr > 0)
    q = q.filter(Plan.partner_id == owner.id) if owner else q.filter(Plan.partner_id.is_(None))
    order = [k for k, _ in choices.PLAN_KINDS]
    return sorted(q.filter(Plan.kind.in_(order)).all(), key=lambda p: order.index(p.kind))


def gives(kind: str, quantity: int = 1) -> str:
    """What a plan gets you, in a line."""
    if kind in PLAN_DAYS:
        span = {"monthly": i18n._("30 days"), "half_yearly": i18n._("6 months"), "yearly": i18n._("12 months")}[kind]
        return i18n._("See as many people as you like for %(span)s: five picks every morning, plus the full list and the map.", span=span)
    if kind == "per_profile":
        return i18n._n("See %(n)s more person, whenever you like.", "See %(n)s more people, whenever you like.", quantity)
    return i18n._("You pay only when we introduce you to someone you both said yes to.")


def ask(db, profile, kind: str, quantity: int = 1):
    """The member asks for a plan. -> the request, or None when that plan is not on offer."""
    plan = next((p for p in plans_for(db, profile) if p.kind == kind), None)
    if not plan:
        return None
    quantity = rates.get(db, "pack_size") if kind == "per_profile" else 1
    owner = seller(profile)
    for old in db.query(PlanRequest).filter(PlanRequest.profile_id == profile.id, PlanRequest.status == "new"):
        old.status, old.decided_at = "cancelled", now()             # one open request at a time
    req = PlanRequest(profile_id=profile.id, partner_id=owner.id if owner else None, plan_kind=kind, quantity=quantity,
                      amount_inr=plan.price_inr * quantity)
    db.add(req)
    db.commit()
    track.hit(db, "upgrade")
    label = choices.PLAN_LABEL[kind] + (f" x {quantity}" if kind == "per_profile" else "")
    if owner:
        whatsapp.send_event(db, "plan_request", owner.whatsapp, [owner.contact_name or owner.brand_name, profile.code,
                                                                 f"{label}, Rs {req.amount_inr}"], name=owner.contact_name)
    else:
        whatsapp.ops_alert(db, f"{profile.code} asked for {label} (Rs {req.amount_inr}). Open Plan requests.")
    return req


def start(db, profile, kind: str, quantity: int = 1):
    """Switch a plan on, or add a pack. A plan bought while one is running is added to the end of it."""
    if kind in PLAN_DAYS:
        begin = profile.plan_until if plan_on(profile) else track.today()
        profile.plan_kind, profile.plan_until = kind, begin + timedelta(days=PLAN_DAYS[kind])
    elif kind == "per_profile":
        profile.extra_profiles = (profile.extra_profiles or 0) + max(1, quantity)
    db.commit()


def mark_paid(db, req, user_id=None, method="UPI", link=""):
    """The seller has the money: record the sale (with its split), start the plan, tell the member."""
    if req.status != "new":
        return None
    payment = ledger.record_sale(db, partner_id=req.partner_id, profile_id=req.profile_id, plan_kind=req.plan_kind,
                                 amount_inr=req.amount_inr, method=method, reference=req.reference or "",
                                 note="Asked for on their page", user_id=user_id)
    req.status, req.decided_at, req.payment_id = "paid", now(), payment.id
    start(db, req.profile, req.plan_kind, req.quantity or 1)
    track.hit(db, "paid")
    p = req.profile
    whatsapp.send_event(db, "plan_active", p.whatsapp, [p.first_name, choices.PLAN_LABEL.get(req.plan_kind, req.plan_kind), link],
                        name=p.full_name)
    return payment


def upi_link(vpa: str, name: str, amount: int, note: str) -> str:
    """A link any UPI app on a phone opens with the payee and amount filled in."""
    return f"upi://pay?pa={quote(vpa)}&pn={quote(name)}&am={amount}&cu=INR&tn={quote(note)}"


def pay_to(db, profile) -> tuple:
    """-> (UPI id, name shown to the payer) for whoever sells to this member; ("", name) when none is set yet."""
    owner = seller(profile)
    if owner:
        return (owner.upi_id or "").strip(), owner.brand_name
    return rates.text(db, "upi_id"), rates.text(db, "upi_name") or "VOW"
