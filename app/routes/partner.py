"""A partner's dashboard: their brand, their prices, their clients, the network, their wallet and sales.

The partner sets any price for their clients. Of what they collect, VOW's share is platform_share_pct
(40) and the rest (60) is theirs. On top, opening a profile from the network costs unlock_price_inr
from their wallet.

The network is everyone active who is not their own client: people VOW onboarded and other brokers'
clients. Brokers, and only brokers, see which is which. Opening another broker's client pays that broker
a share of the price; asking for an introduction goes to that broker; and a sale can be recorded as
shared with them (services/ledger.py). All the numbers are set in the admin dashboard under Prices and limits.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from .. import choices, seed
from ..config import settings
from ..dash import F, act, as_int, form, page, row, table
from ..db import get_db
from markupsafe import Markup

from .. import membership
from ..models import Biodata, IntroRequest, Partner, Payment, Plan, PlanRequest, Profile, Unlock, WalletEntry, WalletTopup, now
from ..security import partner_required
from ..services import ledger, qr, rates, wallet, whatsapp
from ..tenancy import HEX, INK, WASH, Brand, look, resolve_brand
from ..ui import badge, dt, flash, inr, lines, link, render
from .admin import (UPI, decide_request, due, edit_page, edit_save, plan_fields, read_sale, request_rows, save_plans, split_rows,
                    start_from_sale, total)
from .public import create_profile

router = APIRouter(prefix="/partner", include_in_schema=False)


# two colours that work together, to tap instead of picking from a wheel: (name, main, accent)
PALETTES = [("Sea and coral", Brand.primary, Brand.accent), ("Marigold and rose", "#FFC53D", "#FFB3C7"), ("Indigo and peach", "#3D3BF3", "#FFC9A8"),
            ("Forest and sand", "#1F5F4A", "#F2D8A7"), ("Plum and lilac", "#5B2A86", "#E2C7FF"), ("Teal and coral", "#0E8C8C", "#FF8A73"),
            ("Navy and gold", "#14244B", "#F0C24B"), ("Maroon and cream", "#7A1F3D", "#F6E7C8"), ("Lime and mint", "#EBFF57", "#9EF8E8")]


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
    clients_n = db.query(Profile).filter(Profile.partner_id == p.id).count()
    priced = db.query(Plan).filter(Plan.partner_id == p.id, Plan.active.is_(True), Plan.price_inr.isnot(None)).count()
    steps = [(bool(p.tagline), "Make the page yours", "Tagline, logo letters and two colours.", "/partner/brand"),
             (bool(priced), "Set your prices", "Tick the plans you offer and price them.", "/partner/plans"),
             (bool(p.upi_id), "Say where clients pay you", "Your UPI ID, shown when a client asks for a plan.", "/partner/brand"),
             (bool(clients_n), "Add your first clients", "Upload their biodatas, send them your link, or fill the form.", "/partner/biodatas"),
             (wallet.balance(db, p.id) > 0, "Put money in your wallet", f"Opening a network profile costs {inr(price)}.", "/partner/wallet"),
             (p.status == "active", "Get approved", "We review every new partner. Your page goes live the moment we do.", "/partner/how")]
    tiles = [("Clients", clients_n, "/partner/clients"),
             ("You collected", inr(total(db, Payment.amount_inr, Payment.partner_id == p.id)), "/partner/sales"),
             ("Yours to keep", inr(total(db, Payment.partner_share_inr, Payment.partner_id == p.id)), "/partner/sales"),
             ("Earned from other brokers", inr(wallet.earned(db, p.id)), "/partner/wallet"),
             ("Due to VOW", inr(due(db, p.id)), "/partner/sales"),
             ("Introductions to answer", db.query(IntroRequest).filter(IntroRequest.partner_id == p.id, IntroRequest.status == "new").count(),
              "/partner/intros"),
             ("Plan requests to confirm", db.query(PlanRequest).filter(PlanRequest.partner_id == p.id, PlanRequest.status == "new").count(),
              "/partner/requests"),
             ("Wallet balance", inr(wallet.balance(db, p.id)), "/partner/wallet"),
             ("Network profiles opened", db.query(Unlock).filter(Unlock.partner_id == p.id).count(), "/partner/network")]
    notice = {"pending": "Your application is being reviewed. Set up your brand and prices now; your page goes live once approved.",
              "suspended": "Your page is paused. Message us to sort it out."}.get(p.status, "")
    return page(request, user, p.brand_name, tiles=tiles, notice=notice, steps=[] if all(s[0] for s in steps) else steps,
                intro=lines(f"Your page: {settings.public_url}/p/{p.slug}",
                            f"Clients who join through it are yours. Charge them what you like: you keep {100 - share}% "
                            f"and VOW's share is {share}%.",
                            f"Opening a profile from the network costs {inr(price)} from your wallet, on top."),
                links=[("Open your page", f"/p/{p.slug}"), ("Find profiles for a client", "/partner/network"),
                       ("Sell your plans", "/partner/sell"), ("How the money works", "/partner/how")])


@router.get("/how")
def how(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    """The whole arrangement on one page, with today's numbers worked through."""
    return render(request, "partner_how.html", user=user, title="How the money works", x=money_example(db))


def money_example(db) -> dict:
    """Today's rates applied to round numbers, for the explainer pages."""
    share, price = terms(db)
    owner_pct, split_pct = rates.get(db, "network_owner_share_pct"), rates.get(db, "broker_split_pct")
    vow, yours = ledger.split(5000, share)
    big_vow, big_partner = ledger.split(20000, share)
    other = (big_partner * split_pct + 50) // 100
    return dict(share=share, keep=100 - share, price=price, owner_pct=owner_pct, split_pct=split_pct,
                owner_gets=(price * owner_pct + 50) // 100, sale=5000, sale_vow=vow, sale_yours=yours,
                big=20000, big_vow=big_vow, big_other=other, big_yours=big_partner - other, per_day=rates.get(db, "biodata_per_day"))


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
    return render(request, "partner_brand.html", user=user, title="Your brand", p=p, fields=fields, values=values,
                  palettes=PALETTES, look=look(p.color_primary, p.color_accent), vow=Brand(), ink=INK, wash=WASH)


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


# ---------------------------------------------------------------- selling
def priced_plans(db, partner_id) -> list:
    order = [k for k, _ in choices.PLAN_KINDS]
    q = db.query(Plan).filter(Plan.partner_id == partner_id, Plan.active.is_(True), Plan.price_inr.isnot(None), Plan.price_inr > 0)
    return sorted(q.all(), key=lambda pl: order.index(pl.kind))


def pitches(p, link, plans, free, per) -> list:
    """Messages a partner can send as they are: (when to send it, the words)."""
    name = (p.contact_name or "").strip()
    first = name.split()[0] if name else ""
    me = name if len(first.strip(".")) < 3 else first                       # "S. Kohli" stays whole; "Sunita Kohli" is Sunita
    hello = f"Namaste. This is {me} from {p.brand_name}." if me else f"Namaste from {p.brand_name}."
    price = lambda pl: f"{choices.PLAN_LABEL[pl.kind]}: Rs {pl.price_inr:,}"   # noqa: E731
    prices = "\n".join(price(pl) + (" (paid only when an introduction happens)" if pl.kind == "per_match" else "") for pl in plans)
    on_page = "\n".join(price(pl) for pl in plans if pl.kind != "per_match")   # what a client can ask for on their own page
    out = [("To someone new",
            f"{hello} Our matchmaking now runs on a private site, so your name, number and photos are never public. "
            f"It takes about five minutes, one question at a time, and you get five matching profiles every morning. "
            f"The first {free} are free.\n{link}"),
           ("To a client who has started but not finished",
            f"{hello} Your profile is half done. Add a photo and say what matters most to you, and your first five profiles "
            f"arrive tomorrow morning. It is two minutes from where you stopped.\n{link}")]
    if on_page:
        out.append(("When their free profiles run out",
                    f"{hello} You have seen your {free} free profiles. To keep getting five new ones every morning, open your page "
                    f"and choose a plan:\n{on_page}\nPay by UPI and it is switched on the same day. "
                    f"Or invite a friend from your page and {per} more open for free."))
    if plans:
        out.append(("Your price list",
                    f"{p.brand_name} plans\n{prices}\n\nEvery plan: five picks each morning, photos and full biodata, and income shown "
                    f"only when it has been checked. Start free:\n{link}"))
    return out


@router.get("/sell")
def sell(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    """Everything a partner needs to bring a client in and be paid: link, code, words and prices."""
    from .. import membership
    from ..services import qr
    p = user.partner
    share, _ = terms(db)
    link = f"{settings.public_url}/p/{p.slug}"
    plans = priced_plans(db, p.id)
    rows = [dict(label=choices.PLAN_LABEL[pl.kind], gives=membership.gives(pl.kind, 1), price=pl.price_inr,
                 vow=ledger.split(pl.price_inr, share)[0], yours=ledger.split(pl.price_inr, share)[1]) for pl in plans]
    todo = [(p.status == "active", "Your page is not live yet", "Only you can open it until VOW approves you. Set everything up meanwhile.",
             "/partner/how"),
            (bool(plans), "Price at least one plan", "Without a price, a client's page has nothing to ask you for.", "/partner/plans"),
            (bool(p.upi_id), "Add your UPI ID", "It is shown with a pay button when a client asks for a plan.", "/partner/brand")]
    mine = db.query(Profile).filter(Profile.partner_id == p.id)
    return render(request, "partner_sell.html", user=user, title="Sell your plans", p=p, link=link, code=qr.svg(link, 6), rows=rows,
                  share=share, todo=[t for t in todo if not t[0]], joined=mine.filter(Profile.source == "web").count(),
                  waiting=db.query(PlanRequest).filter(PlanRequest.partner_id == p.id, PlanRequest.status == "new").count(),
                  messages=pitches(p, link, plans, rates.get(db, "free_scroll"), rates.get(db, "scroll_per_referral")))


@router.get("/sell/qr.png")
def sell_code(db=Depends(get_db), user=Depends(partner_required)):
    from ..services import qr
    p = user.partner
    return Response(qr.png(f"{settings.public_url}/p/{p.slug}"), media_type="image/png",
                    headers={"Content-Disposition": f'attachment; filename="{p.slug}-join-code.png"'})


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
    from .. import membership
    from .. import prefs as _prefs
    return render(request, "dash_profile.html", user=user, p=p, title=f"{p.full_name} · {p.code}",
                  wants=[_prefs.describe(c) for c in _prefs.load(p) if _prefs.is_set(c)],
                  regions=[_prefs.describe_region(r) for r in _prefs.regions(p)], base="/partner", a=membership.allowance(db, p),
                  biodata=db.query(Biodata).filter(Biodata.profile_id == p.id).first())


def own_client(db, pid, user):
    p = db.get(Profile, pid)
    if not p or p.partner_id != user.partner_id:
        raise HTTPException(404)
    return p


@router.get("/clients/{pid}/edit")
def client_edit(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    return edit_page(request, user, own_client(db, pid, user), "/partner")


@router.post("/clients/{pid}/edit")
async def client_edit_save(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    return await edit_save(request, db, own_client(db, pid, user), "/partner")


# ---------------------------------------------------------------- the VOW network: browse, open, request an intro
def network_pool(db, partner_id):
    """Everyone a partner can open: active, real, and not their own client. Another broker's clients are in it
    only while that broker's page is live."""
    live = [pid for (pid,) in db.query(Partner.id).filter(Partner.status == "active")]
    return db.query(Profile).filter(Profile.status == "active", Profile.is_demo.is_(False),
                                    (Profile.partner_id.is_(None)) | (Profile.partner_id.in_([x for x in live if x != partner_id] or [0])))


@router.get("/network")
def network(request: Request, looking: str = "", city: str = "", client: int = 0, db=Depends(get_db), user=Depends(partner_required)):
    from agents import recommender, wish
    from .. import why as _why
    mine = db.query(Profile).filter(Profile.partner_id == user.partner_id).order_by(Profile.full_name).all()
    for_client = next((c for c in mine if c.id == client), None)
    people = network_pool(db, user.partner_id).all()
    if for_client:
        people = [p for p in people if recommender.fits(for_client, p)]
        rules = wish.rules_for(db, for_client)
        scored = sorted(((recommender.rate(for_client, p, set(), rules), p) for p in people), key=lambda t: -t[0][0])
        cards = [(p, pts, _why.text(reasons, neutral=True)) for (pts, reasons), p in scored]
    else:
        if looking in choices.GENDER:
            people = [p for p in people if p.gender == looking]
        if city.strip():
            people = [p for p in people if city.strip().lower() in p.current_city.lower()]
        cards = [(p, None, "") for p in sorted(people, key=lambda p: -p.id)]
    return render(request, "partner_network.html", user=user, title="Find profiles", cards=cards[:120], mine=mine,
                  for_client=for_client, looking=looking, city=city, opened=wallet.unlocked_ids(db, user.partner_id),
                  balance=wallet.balance(db, user.partner_id), spendable=wallet.spendable(db, user.partner), price=terms(db)[1],
                  owner_gets=money_example(db)["owner_gets"])


@router.post("/network/{pid}/open")
def network_open(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = network_pool(db, user.partner_id).filter(Profile.id == pid).first()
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
    asked = db.query(IntroRequest).filter(IntroRequest.profile_id == p.id, IntroRequest.from_partner_id == user.partner_id).order_by(
        IntroRequest.id.desc()).first()
    return render(request, "partner_profile.html", user=user, title=f"Profile {p.code}", p=p, mine=mine, asked=asked,
                  owner=p.partner if p.partner_id else None)


@router.post("/network/{pid}/intro")
async def network_intro(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = db.get(Profile, pid)
    if not p or pid not in wallet.unlocked_ids(db, user.partner_id):
        raise HTTPException(404)
    f = await request.form()
    client = db.get(Profile, as_int(f.get("client_id")) or 0)
    if not client or client.partner_id != user.partner_id:
        return back(request, f"/network/{pid}", "Pick which client this is for.", "bad")
    db.add(IntroRequest(profile_id=p.id, partner_id=p.partner_id, from_partner_id=user.partner_id,
                        requester_name=f"{client.full_name} (via {user.partner.brand_name})",
                        requester_whatsapp=user.partner.whatsapp, requester_code=client.code,
                        message=(f.get("message") or "").strip()[:1000]))
    db.commit()
    if p.partner_id:        # another broker's client: it is theirs to ask
        whatsapp.send_event(db, "broker_intro", p.partner.whatsapp, [p.partner.contact_name or p.partner.brand_name, p.code,
                                                                     user.partner.brand_name], name=p.partner.contact_name)
        return back(request, f"/network/{pid}", f"Request sent to {p.partner.brand_name}. They ask their client and answer "
                                                 "under Introductions.")
    whatsapp.ops_alert(db, f"{user.partner.brand_name} asked for an intro to {p.code} for client {client.code}")
    return back(request, f"/network/{pid}", "Request sent. VOW asks them first and comes back to you with their answer.")


# ---------------------------------------------------------------- introductions: asked of their clients, and asked by them
def intro_summary(p) -> str:
    """One line a broker may read about someone who is not their client: no name, no number."""
    return ", ".join(str(x) for x in (f"{p.gender}, {p.age}", p.current_city.split(",")[0], p.work_field, p.education_degree) if x)


@router.get("/intros")
def intros(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    me = user.partner_id
    brands = {p.id: p for p in db.query(Partner)}
    incoming, outgoing = [], []
    for r in db.query(IntroRequest).filter(IntroRequest.partner_id == me).order_by(IntroRequest.id.desc()).limit(200):
        asker = db.query(Profile).filter(Profile.code == r.requester_code).first() if r.requester_code else None
        broker = brands.get(r.from_partner_id)
        who_asks = lines(broker.brand_name, f"WhatsApp +{broker.whatsapp}" if r.status in ("approved", "connected") else "") if broker \
            else "A member of VOW" if asker else "A visitor to the map"
        acts = [act("My client says yes", f"/partner/intros/{r.id}", "good", status="approved"),
                act("Decline", f"/partner/intros/{r.id}", status="declined")] if r.status == "new" else \
            [act("We have introduced them", f"/partner/intros/{r.id}", status="connected")] if r.status == "approved" and broker else []
        incoming.append(row([dt(r.created_at), lines(link(f"/partner/clients/{r.profile_id}", r.profile.code), r.profile.full_name),
                             who_asks, lines(intro_summary(asker), link(f"/partner/intros/{r.id}", "See their card")) if asker else "",
                             r.message if broker else "", badge(r.status)], acts))
    for r in db.query(IntroRequest).filter(IntroRequest.from_partner_id == me).order_by(IntroRequest.id.desc()).limit(200):
        owner = brands.get(r.partner_id)
        client = db.query(Profile).filter(Profile.code == r.requester_code).first()
        outgoing.append(row([dt(r.created_at), lines(client.code, client.full_name) if client else r.requester_code,
                             lines(link(f"/partner/network/{r.profile_id}", r.profile.code), intro_summary(r.profile)),
                             lines(owner.brand_name, f"WhatsApp +{owner.whatsapp}" if r.status in ("approved", "connected") else "")
                             if owner else "VOW", badge(r.status)]))
    return page(request, user, "Introductions",
                intro="When someone wants to meet one of your clients, you ask your client and answer here. When another broker "
                      "says yes to you, each of you sees the other's WhatsApp so you can bring the families together. "
                      "Names and numbers of the two people stay with their own broker until then.",
                tables=[table("Asked of your clients", ["When", "Your client", "Who is asking", "Their client", "Note", "Status"],
                              incoming, "Nobody has asked for one of your clients yet."),
                        table("Asked by you", ["When", "For your client", "Profile", "Looked after by", "Status"], outgoing,
                              "Open a profile under Find profiles and ask for an introduction.")])


@router.get("/intros/{rid}")
def intro_card(rid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    """The card of the person who wants to meet this partner's client: shown because they asked, with no name or number."""
    r = db.get(IntroRequest, rid)
    asker = db.query(Profile).filter(Profile.code == r.requester_code).first() if r and r.requester_code else None
    if not r or r.partner_id != user.partner_id or not asker:
        raise HTTPException(404)
    return render(request, "partner_profile.html", user=user, title=f"Asking to meet {r.profile.code}", p=asker, mine=[], asked=None,
                  owner=None, request_for=r)


@router.post("/intros/{rid}")
async def intro_answer(rid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    r, status = db.get(IntroRequest, rid), (await request.form()).get("status")
    if not r or r.partner_id != user.partner_id or status not in ("approved", "declined", "connected"):
        raise HTTPException(404)
    if (r.status, status) not in (("new", "approved"), ("new", "declined"), ("approved", "connected")):
        return back(request, "/intros", "That request has already moved on.", "bad")
    r.status = status
    db.commit()
    asker = db.get(Partner, r.from_partner_id) if r.from_partner_id else None
    if asker and status in ("approved", "declined"):
        whatsapp.send_event(db, "broker_intro_answer", asker.whatsapp,
                            [asker.contact_name or asker.brand_name, r.profile.code, "yes" if status == "approved" else "no"],
                            name=asker.contact_name)
    if status == "approved" and not asker:
        whatsapp.ops_alert(db, f"{user.partner.brand_name}'s client {r.profile.code} said yes to an introduction. Connect them.")
    return back(request, "/intros", {"approved": "Marked yes." + (f" You and {asker.brand_name} can now see each other's WhatsApp."
                                                                   if asker else " VOW will connect the two of them."),
                                     "declined": "Declined.", "connected": "Marked as introduced."}[status])


@router.get("/wallet")
def wallet_page(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = user.partner
    rows = [row([dt(e.created_at), wallet.KINDS.get(e.kind, e.kind), e.note, inr(e.amount_inr)])
            for e in db.query(WalletEntry).filter(WalletEntry.partner_id == p.id).order_by(WalletEntry.id.desc()).limit(300)]
    price = terms(db)[1]
    tiles = [("Balance", inr(wallet.balance(db, p.id)), "#"), ("You can spend", inr(max(0, wallet.spendable(db, p))), "#"),
             ("Cost per profile", inr(price), "#")]
    tiles.append(("Earned from other brokers", inr(wallet.earned(db, p.id)), "#"))
    vpa, payee = rates.text(db, "upi_id"), rates.text(db, "upi_name") or "VOW"
    forms, notice = [], ""
    if vpa:                                  # pay VOW from any UPI app, then say how much and give the reference
        pay = membership.upi_link(vpa, payee, 0, f"Wallet {p.slug}").replace("&am=0", "")
        aside = Markup('<span class="qr">%s</span><p class="fine">Pay <b>%s</b> at <b class="copy" style="display:inline-block">%s</b> from any UPI '
                       'app, or point your phone camera at the code. <a class="nb" href="%s">Open my UPI app</a></p>') % (qr.svg(pay, 4), payee, vpa, pay)
        forms.append(form("Add money", "/partner/wallet/topup", [
            F("amount_inr", "How much did you pay? (₹)", "number", min=100, max=500000, required=True, ui="amount", unit="rupees",
              quick=[500, 1000, 2500, 5000]),
            F("reference", "UPI reference number", required=True, maxlength=80, placeholder="12 digits, from your UPI app",
              help="So we can find your payment. Your wallet goes up when we see the money, usually the same day.")],
            "I have paid", aside=aside))
    else:
        notice = "VOW has not set where to pay yet. Message us and we will add money to your wallet by hand."
    asked = [row([dt(t.created_at), inr(t.amount_inr), t.reference, badge("pending")])
             for t in db.query(WalletTopup).filter(WalletTopup.partner_id == p.id, WalletTopup.status == "new").order_by(WalletTopup.id.desc())]
    return page(request, user, "Wallet", tiles=tiles, forms=forms, notice=notice,
                intro=f"Opening a network profile costs {inr(price)}, taken from this wallet. When another broker opens one of "
                      "your clients, or shares a sale with you, your part lands here: spend it on profiles, or ask us to pay it "
                      "out. Your own sales are separate: see Your sales.",
                top_tables=[table("Waiting for VOW to confirm", ["When", "Amount", "Reference", ""], asked)] if asked else [],
                tables=[table("Activity", ["When", "What", "Note", "Amount"], rows, "Nothing yet.")])


@router.post("/wallet/topup")
async def wallet_topup(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    """The partner has paid VOW from their UPI app. Nothing is added yet: a person at VOW confirms the money came."""
    p, f = user.partner, await request.form()
    amount, ref = as_int(f.get("amount_inr"), 100, 500000), re.sub(r"\s+", "", f.get("reference") or "")[:80]
    if not amount or len(ref) < 6:
        return back(request, "/wallet", "Enter the amount you paid and the reference number from your UPI app.", "bad")
    if db.query(WalletTopup).filter(WalletTopup.reference == ref).first():
        return back(request, "/wallet", "That reference is already with us. If it is still waiting, we are checking it.", "bad")
    db.add(WalletTopup(partner_id=p.id, amount_inr=amount, reference=ref))
    db.commit()
    whatsapp.ops_alert(db, f"{p.brand_name} says they paid {inr(amount)} into their wallet (ref {ref}). Confirm it under Partner wallets.")
    return back(request, "/wallet", f"Thank you. {inr(amount)} goes into your wallet as soon as we see the money, usually the same day.")


@router.get("/sales")
def sales(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    rec = form("Record a sale", "/partner/sales", [
        F("profile_code", "Client code", placeholder="Optional"),
        F("plan_kind", "Plan", "select", options=choices.PLAN_KINDS, required=True),
        F("amount_inr", "Amount you collected (₹)", "number", min=1, required=True),
        F("method", "How", "select", options=choices.PAY_METHODS), F("reference", "Reference", placeholder="UPI ref, receipt no."),
        F("shared_code", "Shared with another broker? Their client's code", placeholder="Leave empty if not",
          help=f"When the match was with another broker's client. {rates.get(db, 'broker_split_pct')}% of your share goes to "
               "them through VOW, so neither of you has to chase the other."),
        F("note", "Note")], "Record sale",
        intro=f"Record each payment a client makes to you. You keep {100 - terms(db)[0]}%; VOW's share is {terms(db)[0]}%, "
              "fixed when you record the sale. It shows as due until VOW marks it received. If the client code is given, "
              "their plan starts at once.")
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
