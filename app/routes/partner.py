"""A middleman's dashboard: their brand, their prices, their clients, their earnings."""
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func

from .. import choices, seed
from ..config import settings
from ..dash import F, form, page, row, table
from ..db import get_db
from ..models import Partner, Payment, Plan, Profile
from ..security import partner_required
from ..services import ledger, whatsapp
from ..tenancy import HEX, resolve_brand
from ..ui import badge, dt, flash, inr, lines, link, render
from .admin import PAY_COLUMNS, payment_rows, plan_fields, read_payment, save_plans
from .public import create_profile

router = APIRouter(prefix="/partner", include_in_schema=False)
KEEP = 100 - settings.platform_share_pct


def back(request, path, msg=None, kind="ok"):
    if msg:
        flash(request, msg, kind)
    return RedirectResponse("/partner" + path, status_code=303)


@router.get("")
def overview(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = user.partner
    total = lambda col, *flt: db.query(func.coalesce(func.sum(col), 0)).filter(Payment.partner_id == p.id, *flt).scalar()  # noqa: E731
    tiles = [("Clients", db.query(Profile).filter(Profile.partner_id == p.id).count(), "/partner/clients"),
             ("Collected", inr(total(Payment.amount_inr)), "/partner/payments"),
             (f"Yours ({KEEP}%)", inr(total(Payment.partner_share_inr)), "/partner/payments"),
             ("VOW's share still to send", inr(total(Payment.platform_share_inr, Payment.settled.is_(False))), "/partner/payments")]
    notice = {"pending": "Your application is being reviewed. You can set up your brand and plans now; your page goes live once approved.",
              "suspended": "Your page is paused. Message us to sort it out."}.get(p.status, "")
    return page(request, user, p.brand_name, tiles=tiles, notice=notice,
                intro=lines(f"Your page: /p/{p.slug}", "Share this link with clients. Anyone who joins through it is yours."),
                links=[("Open your page", f"/p/{p.slug}"), ("Add a client", "/partner/clients/new")])


@router.get("/brand")
def brand(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = user.partner
    fields = [F("brand_name", "Brand name", required=True, maxlength=80), F("tagline", "Tagline", maxlength=160),
              F("logo_text", "Logo letters", maxlength=4, help="Up to four letters, shown in your logo badge."),
              F("color_primary", "Main colour", "color"), F("color_accent", "Accent colour", "color"),
              F("whatsapp", "WhatsApp number", "tel"), F("city", "City"),
              F("custom_domain", "Your own domain", placeholder="matches.yourname.in",
                help="Optional. Point the domain at VOW, then tell us so we can switch it on.")]
    values = {f["name"]: getattr(p, f["name"]) or "" for f in fields}
    return page(request, user, "Your brand", intro="This is what your clients see. Change it any time.",
                forms=[form("", "/partner/brand", fields, "Save brand", values)], links=[("Preview your page", f"/p/{p.slug}")])


@router.post("/brand")
async def brand_save(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p, f = user.partner, await request.form()
    name = (f.get("brand_name") or "").strip()
    if len(name) < 3:
        return back(request, "/brand", "Brand name needs at least three letters.", "bad")
    p.brand_name, p.tagline = name[:80], (f.get("tagline") or "").strip()[:160]
    p.logo_text = re.sub(r"[^A-Za-z0-9]", "", f.get("logo_text") or "")[:4].upper()
    for key in ("color_primary", "color_accent"):
        if HEX.match(f.get(key) or ""):
            setattr(p, key, f.get(key))
    p.whatsapp = whatsapp.normalise(f.get("whatsapp") or "") or p.whatsapp
    p.city = (f.get("city") or "").strip()[:80]
    domain = (f.get("custom_domain") or "").strip().lower()
    if domain and not re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", domain):
        return back(request, "/brand", "That does not look like a domain.", "bad")
    if domain and db.query(Partner).filter(Partner.custom_domain == domain, Partner.id != p.id).first():
        return back(request, "/brand", "That domain is already in use.", "bad")
    p.custom_domain = domain or None
    db.commit()
    return back(request, "/brand", "Brand saved.")


@router.get("/plans")
def plans(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    seed.ensure_plans(db, user.partner_id)
    fields, values = plan_fields(db.query(Plan).filter(Plan.partner_id == user.partner_id).all())
    return page(request, user, "Your plans",
                intro=f"Set your own prices. Tick the plans you want to offer. You keep {KEEP}% of every payment; VOW keeps "
                      f"{settings.platform_share_pct}%.",
                forms=[form("", "/partner/plans", fields, "Save plans", values)])


@router.post("/plans")
async def plans_save(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    save_plans(await request.form(), db.query(Plan).filter(Plan.partner_id == user.partner_id).all())
    db.commit()
    return back(request, "/plans", "Plans saved.")


@router.get("/clients")
def clients(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    rows = [row([lines(link(f"/partner/clients/{c.id}", c.code), c.full_name), f"{c.gender}, {c.age}", c.current_city,
                 badge(c.income_status), badge(c.status), "Your form" if c.source == "partner" else "Your link", dt(c.created_at)])
            for c in db.query(Profile).filter(Profile.partner_id == user.partner_id).order_by(Profile.id.desc())]
    return page(request, user, "Your clients", links=[("Add a client", "/partner/clients/new")],
                tables=[table("", ["Client", "Who", "City", "Income", "Status", "Came via", "Joined"], rows,
                              "No clients yet. Add one, or share your page link.")])


@router.get("/clients/new")
def client_new(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    return render(request, "dash_client_new.html", user=user, title="Add a client", values={}, errors={},
                  brand=resolve_brand(request, db, user.partner.slug, user))


@router.post("/clients/new")
async def client_create(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    profile, again = await create_profile(db, await request.form(), partner_id=user.partner_id, user_id=user.id, source="partner")
    if again:
        return render(request, "dash_client_new.html", status_code=422, user=user, title="Add a client",
                      values=again[0], errors=again[1], brand=resolve_brand(request, db, user.partner.slug, user))
    return back(request, "/clients", f"Added {profile.full_name}. Their code is {profile.code}.")


@router.get("/clients/{pid}")
def client_view(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = db.get(Profile, pid)
    if not p or p.partner_id != user.partner_id:
        raise HTTPException(404)
    return render(request, "dash_profile.html", user=user, p=p, title=f"{p.full_name} · {p.code}", base="/partner")


@router.get("/payments")
def payments(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    rec = form("Record a payment", "/partner/payments", [
        F("profile_code", "Client code", placeholder="Optional"),
        F("plan_kind", "Plan", "select", options=choices.PLAN_KINDS, required=True),
        F("amount_inr", "Amount collected (₹)", "number", min=1, required=True),
        F("method", "How", "select", options=choices.PAY_METHODS), F("reference", "Reference", placeholder="UPI ref, receipt no."),
        F("note", "Note")], "Record payment",
        intro=f"Log what you collect from a client. {KEEP}% is yours; send VOW its {settings.platform_share_pct}%.")
    q = db.query(Payment).filter(Payment.partner_id == user.partner_id)
    return page(request, user, "Payments", forms=[rec],
                tables=[table("Your ledger", PAY_COLUMNS, payment_rows(db, q), "No payments recorded yet.")])


@router.post("/payments")
async def payment_add(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    if user.partner.status != "active":
        return back(request, "/payments", "You can record payments once your page is approved.", "bad")
    kw, err = await read_payment(request, db, user.partner_id)
    if err:
        return back(request, "/payments", err, "bad")
    p = ledger.record_payment(db, user_id=user.id, **kw)
    return back(request, "/payments", f"Recorded. Yours: {inr(p.partner_share_inr)}. VOW's share: {inr(p.platform_share_inr)}.")
