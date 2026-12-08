"""A partner's dashboard: their brand, their prices, their clients, the VOW network, their wallet and sales.

The partner sets any price for their clients. Of what they collect, VOW's share is platform_share_pct
(40) and the rest (60) is theirs. On top, opening a profile that VOW onboarded costs unlock_price_inr
from their wallet. Both numbers are set in the admin dashboard under Prices and limits.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from .. import choices, seed
from ..config import settings
from ..dash import F, as_int, form, page, row, table
from ..db import get_db
from ..models import IntroRequest, Partner, Payment, Plan, PlanRequest, Profile, Unlock, WalletEntry
from ..security import partner_required
from ..services import ledger, rates, wallet, whatsapp
from ..tenancy import HEX, resolve_brand
from ..ui import badge, dt, flash, inr, lines, link, render
from .admin import UPI, decide_request, due, plan_fields, read_sale, request_rows, save_plans, split_rows, start_from_sale, total
from .public import create_profile

router = APIRouter(prefix="/partner", include_in_schema=False)


def terms(db):
    """-> (VOW's share in percent, price to open one VOW profile)."""
    return rates.get(db, "platform_share_pct"), rates.get(db, "unlock_price_inr")


def back(request, path, msg=None, kind="ok"):
    if msg:
        flash(request, msg, kind)
    return RedirectResponse("/partner" + path, status_code=303)


@router.get("")
def overview(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = user.partner
    share, price = terms(db)
    tiles = [("Clients", db.query(Profile).filter(Profile.partner_id == p.id).count(), "/partner/clients"),
             ("You collected", inr(total(db, Payment.amount_inr, Payment.partner_id == p.id)), "/partner/sales"),
             ("Yours to keep", inr(total(db, Payment.partner_share_inr, Payment.partner_id == p.id)), "/partner/sales"),
             ("Due to VOW", inr(due(db, p.id)), "/partner/sales"),
             ("Plan requests to confirm", db.query(PlanRequest).filter(PlanRequest.partner_id == p.id, PlanRequest.status == "new").count(),
              "/partner/requests"),
             ("Wallet balance", inr(wallet.balance(db, p.id)), "/partner/wallet"),
             ("VOW profiles opened", db.query(Unlock).filter(Unlock.partner_id == p.id).count(), "/partner/network")]
    notice = {"pending": "Your application is being reviewed. Set up your brand and prices now; your page goes live once approved.",
              "suspended": "Your page is paused. Message us to sort it out."}.get(p.status, "")
    return page(request, user, p.brand_name, tiles=tiles, notice=notice,
                intro=lines(f"Your page: {settings.public_url}/p/{p.slug}",
                            f"Clients who join through it are yours. Charge them what you like: you keep {100 - share}% "
                            f"and VOW's share is {share}%.",
                            f"Opening a profile from the VOW network costs {inr(price)} from your wallet, on top."),
                links=[("Open your page", f"/p/{p.slug}"), ("Find profiles for a client", "/partner/network"),
                       ("Add a client", "/partner/clients/new")])


@router.get("/brand")
def brand(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = user.partner
    fields = [F("brand_name", "Brand name", required=True, maxlength=80), F("tagline", "Tagline", maxlength=160),
              F("logo_text", "Logo letters", maxlength=4, help="Up to four letters, shown in your logo badge."),
              F("color_primary", "Main colour", "color"), F("color_accent", "Accent colour", "color"),
              F("whatsapp", "WhatsApp number", "tel"), F("city", "City"),
              F("upi_id", "Your UPI ID", placeholder="yourname@bank", maxlength=80,
                help="Where your clients pay you. Shown with a pay button when a client asks for one of your plans."),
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
    vpa = (f.get("upi_id") or "").strip()
    if vpa and not UPI.match(vpa):
        return back(request, "/brand", "That does not look like a UPI ID. It reads like name@bank.", "bad")
    p.upi_id = vpa[:80]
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
    return page(request, user, "Your prices",
                intro="What you charge your clients. Tick the plans you offer; they show on your page. Clients pay you "
                      f"directly; you keep {100 - terms(db)[0]}% of each sale.",
                forms=[form("", "/partner/plans", fields, "Save prices", values)])


@router.post("/plans")
async def plans_save(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    save_plans(await request.form(), db.query(Plan).filter(Plan.partner_id == user.partner_id).all())
    db.commit()
    return back(request, "/plans", "Prices saved.")


# ---------------------------------------------------------------- clients
@router.get("/clients")
def clients(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    rows = [row([lines(link(f"/partner/clients/{c.id}", c.code), c.full_name), f"{c.gender}, {c.age}", c.current_city,
                 badge(c.income_status), badge(c.status), "You added them" if c.source == "partner" else "Your link",
                 link(f"/partner/network?client={c.id}", "Find matches"), dt(c.created_at)])
            for c in db.query(Profile).filter(Profile.partner_id == user.partner_id).order_by(Profile.id.desc())]
    return page(request, user, "Your clients", links=[("Add a client", "/partner/clients/new")],
                intro=f"Or send clients your link and they answer a few questions themselves: {settings.public_url}/p/{user.partner.slug}/start",
                tables=[table("", ["Client", "Who", "City", "Income", "Status", "Came via", "Network", "Joined"], rows,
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
    from .. import prefs as _prefs
    return render(request, "dash_profile.html", user=user, p=p, title=f"{p.full_name} · {p.code}",
                  wants=[_prefs.describe(c) for c in _prefs.load(p) if _prefs.is_set(c)],
                  regions=[_prefs.describe_region(r) for r in _prefs.regions(p)], base="/partner")


# ---------------------------------------------------------------- the VOW network: browse, open, request an intro
def network_pool(db):
    return db.query(Profile).filter(Profile.partner_id.is_(None), Profile.status == "active", Profile.is_demo.is_(False))


@router.get("/network")
def network(request: Request, looking: str = "", city: str = "", client: int = 0, db=Depends(get_db), user=Depends(partner_required)):
    from agents import recommender
    mine = db.query(Profile).filter(Profile.partner_id == user.partner_id).order_by(Profile.full_name).all()
    for_client = next((c for c in mine if c.id == client), None)
    people = network_pool(db).all()
    if for_client:
        people = [p for p in people if recommender.fits(for_client, p)]
        scored = sorted(((recommender.rate(for_client, p, set(), {}), p) for p in people), key=lambda t: -t[0][0])
        cards = [(p, pts, why) for (pts, why), p in scored]
    else:
        if looking in choices.GENDER:
            people = [p for p in people if p.gender == looking]
        if city.strip():
            people = [p for p in people if city.strip().lower() in p.current_city.lower()]
        cards = [(p, None, "") for p in sorted(people, key=lambda p: -p.id)]
    return render(request, "partner_network.html", user=user, title="Find profiles", cards=cards[:120], mine=mine,
                  for_client=for_client, looking=looking, city=city, opened=wallet.unlocked_ids(db, user.partner_id),
                  balance=wallet.balance(db, user.partner_id), spendable=wallet.spendable(db, user.partner), price=terms(db)[1])


@router.post("/network/{pid}/open")
def network_open(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = network_pool(db).filter(Profile.id == pid).first()
    if not p:
        raise HTTPException(404)
    if user.partner.status != "active":
        return back(request, "/network", "You can open profiles once your page is approved.", "bad")
    try:
        wallet.unlock(db, user.partner, p, user.id)
    except ValueError as exc:
        return back(request, "/wallet", str(exc), "bad")
    return back(request, f"/network/{pid}")


@router.get("/network/{pid}")
def network_view(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = db.get(Profile, pid)
    if not p or pid not in wallet.unlocked_ids(db, user.partner_id):
        raise HTTPException(404)
    mine = db.query(Profile).filter(Profile.partner_id == user.partner_id).order_by(Profile.full_name).all()
    return render(request, "partner_profile.html", user=user, title=f"Profile {p.code}", p=p, mine=mine)


@router.post("/network/{pid}/intro")
async def network_intro(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = db.get(Profile, pid)
    if not p or pid not in wallet.unlocked_ids(db, user.partner_id):
        raise HTTPException(404)
    f = await request.form()
    client = db.get(Profile, as_int(f.get("client_id")) or 0)
    if not client or client.partner_id != user.partner_id:
        return back(request, f"/network/{pid}", "Pick which client this is for.", "bad")
    db.add(IntroRequest(profile_id=p.id, partner_id=user.partner_id, requester_name=f"{client.full_name} (via {user.partner.brand_name})",
                        requester_whatsapp=user.partner.whatsapp, requester_code=client.code,
                        message=(f.get("message") or "").strip()[:1000]))
    db.commit()
    whatsapp.ops_alert(db, f"{user.partner.brand_name} asked for an intro to {p.code} for client {client.code}")
    return back(request, f"/network/{pid}", "Request sent. VOW asks them first and comes back to you with their answer.")


@router.get("/wallet")
def wallet_page(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = user.partner
    rows = [row([dt(e.created_at), {"topup": "Money added", "unlock": "Profile opened", "adjust": "Adjustment"}.get(e.kind, e.kind),
                 e.note, inr(e.amount_inr)])
            for e in db.query(WalletEntry).filter(WalletEntry.partner_id == p.id).order_by(WalletEntry.id.desc()).limit(300)]
    price = terms(db)[1]
    tiles = [("Balance", inr(wallet.balance(db, p.id)), "#"), ("You can spend", inr(max(0, wallet.spendable(db, p))), "#"),
             ("Cost per profile", inr(price), "#")]
    return page(request, user, "Wallet", tiles=tiles,
                intro=f"Opening a VOW profile costs {inr(price)}, taken from this wallet. To add money, pay VOW and send "
                      "us the reference; your balance updates when we record it. Your sales are separate: see Your sales.",
                tables=[table("Activity", ["When", "What", "Note", "Amount"], rows, "Nothing yet.")])


@router.get("/sales")
def sales(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    rec = form("Record a sale", "/partner/sales", [
        F("profile_code", "Client code", placeholder="Optional"),
        F("plan_kind", "Plan", "select", options=choices.PLAN_KINDS, required=True),
        F("amount_inr", "Amount you collected (₹)", "number", min=1, required=True),
        F("method", "How", "select", options=choices.PAY_METHODS), F("reference", "Reference", placeholder="UPI ref, receipt no."),
        F("note", "Note")], "Record sale",
        intro=f"Record each payment a client makes to you. You keep {100 - terms(db)[0]}%; VOW's share is {terms(db)[0]}%, "
              "fixed when you record the sale. It shows as due until VOW marks it received.")
    q = db.query(Payment).filter(Payment.partner_id == user.partner_id)
    pid = user.partner_id
    tiles = [("You collected", inr(total(db, Payment.amount_inr, Payment.partner_id == pid)), "#"),
             ("Yours to keep", inr(total(db, Payment.partner_share_inr, Payment.partner_id == pid)), "#"),
             ("Due to VOW", inr(due(db, pid)), "#")]
    return page(request, user, "Your sales", tiles=tiles, forms=[rec],
                tables=[table("", ["When", "Client", "Plan", "Collected", "You keep", "VOW's share", "How", "VOW's share is"],
                              split_rows(q, mine=True), "No sales recorded yet.")])


@router.post("/sales")
async def sale_add(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    kw, err = await read_sale(request, db, user.partner_id)
    if err:
        return back(request, "/sales", err, "bad")
    payment = ledger.record_sale(db, user_id=user.id, **kw)
    return back(request, "/sales", "Sale recorded." + start_from_sale(db, payment))


# ---------------------------------------------------------------- plan requests from their clients
@router.get("/requests")
def plan_requests(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = user.partner
    return page(request, user, "Plan requests",
                intro="Clients who asked for one of your plans on their page. They pay you directly. When the money has "
                      f"reached you, mark it paid: the sale is recorded, you keep {100 - terms(db)[0]}%, and their plan starts.",
                notice="" if p.upi_id else "Your clients cannot see where to pay yet. Add your UPI ID under Your brand.",
                links=[("Your prices", "/partner/plans"), ("Your brand", "/partner/brand")],
                tables=[table("", ["Asked", "Client", "Plan", "Amount", "UPI reference", "Status"],
                              request_rows(db.query(PlanRequest).filter(PlanRequest.partner_id == p.id), "/partner"),
                              "No client has asked for a plan yet. They can, from their own page, once your prices are set.")])


@router.post("/requests/{rid}")
async def plan_request_decide(rid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    msg = decide_request(db, rid, (await request.form()).get("action"), user, partner_id=user.partner_id)
    return back(request, "/requests", msg or "That request is not open.", "ok" if msg else "bad")
