"""A partner's dashboard: their brand, their prices, their clients, the network, their wallet and sales.

The partner sets any price for their clients. Of what they collect, VOW's share is platform_share_pct
(40) and the rest (60) is theirs. On top, opening a profile from the network costs unlock_price_inr
from their wallet.

The network is everyone active who is not their own client: people VOW onboarded and other brokers'
clients. Brokers, and only brokers, see which is which. Looking is free and shows every detail but the name,
the number and the photos. Opening a profile (unlock_price_inr) adds the photos, when the client's own broker
lets them be shown, and says which broker looks after the person, with that broker's WhatsApp. Opening another
broker's client pays that broker a share of the price. A broker chooses for each client how far the profile
goes (app/visible.py). When two brokers' clients match they settle the commission between themselves; no sale
is shared through VOW. All the numbers are set in the admin dashboard under Prices and limits.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import func

from .. import choices, i18n, seed, track, visible
from ..config import settings
from ..dash import F, act, as_int, form, page, row, table
from ..db import get_db
from ..i18n import N_, _
from markupsafe import Markup, escape

from .. import membership
from ..models import (BOTH_SAID_YES, Biodata, IntroRequest, Partner, Payment, Pick, Plan, PlanRequest, Profile, Unlock, WalletEntry,
                      WalletTopup, now)
from ..security import partner_required
from ..services import ledger, qr, rates, wallet, whatsapp
from ..tenancy import HEX, INK, WASH, Brand, look, resolve_brand
from ..ui import badge, dt, flash, inr, lines, link, render, vow_contact, wa_link
from .admin import (UPI, decide_request, due, edit_page, edit_save, read_sale, request_rows, save_plans, split_rows, start_from_sale,
                    total)
from .public import create_profile

router = APIRouter(prefix="/partner", include_in_schema=False)


# two colours that work together, to tap instead of picking from a wheel: (name, main, accent)
PALETTES = [(N_("Sea and coral"), Brand.primary, Brand.accent), (N_("Marigold and rose"), "#FFC53D", "#FFB3C7"),
            (N_("Indigo and peach"), "#3D3BF3", "#FFC9A8"), (N_("Forest and sand"), "#1F5F4A", "#F2D8A7"),
            (N_("Plum and lilac"), "#5B2A86", "#E2C7FF"), (N_("Teal and coral"), "#0E8C8C", "#FF8A73"),
            (N_("Navy and gold"), "#14244B", "#F0C24B"), (N_("Maroon and cream"), "#7A1F3D", "#F6E7C8"),
            (N_("Lime and mint"), "#EBFF57", "#9EF8E8")]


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
    steps = [(bool(p.tagline), _("Make the page yours"), _("Tagline, logo letters and two colours."), "/partner/brand"),
             (bool(priced), _("Set your prices"), _("Tick the plans you offer and price them."), "/partner/plans"),
             (bool(p.upi_id), _("Say where clients pay you"), _("Your UPI ID, shown when a client asks for a plan."), "/partner/brand"),
             (bool(clients_n), _("Add your first clients"), _("Upload their biodatas, send them your link, or fill the form."),
              "/partner/biodatas"),
             (wallet.balance(db, p.id) > 0, _("Put money in your wallet"), _("Opening a network profile costs %(price)s.", price=inr(price)),
              "/partner/wallet"),
             (p.status == "active", _("Get approved"), _("We review every new partner. Your page goes live the moment we do."), "/partner/how")]
    tiles = [(_("Clients"), clients_n, "/partner/clients"),
             (_("You collected"), inr(total(db, Payment.amount_inr, Payment.partner_id == p.id)), "/partner/sales"),
             (_("Yours to keep"), inr(total(db, Payment.partner_share_inr, Payment.partner_id == p.id)), "/partner/sales"),
             (_("Earned from other brokers"), inr(wallet.earned(db, p.id)), "/partner/wallet"),
             (_("Due to VOW"), inr(due(db, p.id)), "/partner/sales"),
             (_("Introductions to answer"),
              db.query(IntroRequest).filter(IntroRequest.partner_id == p.id, IntroRequest.status == "new").count(), "/partner/intros"),
             (_("Both said yes, to introduce"), db.query(IntroRequest).filter(
                 (IntroRequest.partner_id == p.id) | (IntroRequest.from_partner_id == p.id), IntroRequest.status == "approved").count(),
              "/partner/intros"),
             (_("Plan requests to confirm"),
              db.query(PlanRequest).filter(PlanRequest.partner_id == p.id, PlanRequest.status == "new").count(), "/partner/requests"),
             (_("Wallet balance"), inr(wallet.balance(db, p.id)), "/partner/wallet"),
             (_("Network profiles opened"), db.query(Unlock).filter(Unlock.partner_id == p.id).count(), "/partner/network")]
    notice = {"pending": _("Your application is being reviewed. Set up your brand and prices now; your page goes live once approved."),
              "suspended": _("Your page is paused. Message us to sort it out.")}.get(p.status, "")
    setting_up = not all(s[0] for s in steps)
    # the whole job in four lines, for as long as they are new to it: until the first sale is recorded
    new_here = setting_up or not db.query(Payment).filter(Payment.partner_id == p.id).count()
    guide = [Markup(_('<b><a href="/partner/clients">Add your clients.</a></b> Upload their biodatas, send them your link, or fill '
                      'the form for them.')),
             Markup(_('<b><a href="/partner/network">Find people for them.</a></b> Look through the whole network for free, and '
                      'open the ones worth it.')),
             Markup(_('<b><a href="/partner/intros">Show them, and talk to the other broker.</a></b> Put a profile on your '
                      "client's page, or message the broker who looks after that person.")),
             Markup(_('<b><a href="/partner/sell">Get paid.</a></b> Your client buys from you on their own page and pays you by UPI. '
                      'You keep %(keep)s%% of it.', keep=100 - share))]
    return page(request, user, p.brand_name, tiles=tiles, notice=notice, steps=steps if setting_up else [], guide=guide if new_here else [],
                intro=lines(_("Your page: %(link)s", link=f"{settings.public_url}/p/{p.slug}"),
                            _("Clients who join through it are yours. Charge them what you like: you keep %(keep)s%% and VOW's share "
                              "is %(share)s%%.", keep=100 - share, share=share),
                            _("Opening a profile from the network costs %(price)s from your wallet, on top.", price=inr(price))),
                links=[(_("Open your page"), f"/p/{p.slug}"), (_("Find profiles for a client"), "/partner/network"),
                       (_("Sell your plans"), "/partner/sell"), (_("How the money works"), "/partner/how")])


@router.get("/how")
def how(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    """The whole arrangement on one page, with today's numbers worked through."""
    return render(request, "partner_how.html", user=user, title="How the money works", x=money_example(db))


def money_example(db) -> dict:
    """Today's rates applied to round numbers, for the explainer pages."""
    share, price = terms(db)
    owner_pct = rates.get(db, "network_owner_share_pct")
    vow, yours = ledger.split(5000, share)
    return dict(share=share, keep=100 - share, price=price, owner_pct=owner_pct, owner_gets=(price * owner_pct + 50) // 100,
                sale=5000, sale_vow=vow, sale_yours=yours, per_day=rates.get(db, "biodata_per_day"), free=rates.get(db, "free_scroll"))


@router.get("/brand")
def brand(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = user.partner
    fields = [F("brand_name", "Brand name", required=True, maxlength=80), F("tagline", "Tagline", maxlength=160),
              F("logo_text", "Logo letters", maxlength=4, help="Up to four letters, shown in your logo badge."),
              F("color_primary", "Main colour", "color"), F("color_accent", "Accent colour", "color"),
              F("whatsapp", "WhatsApp number", "tel", help="Your clients and other brokers message you here."), F("city", "City"),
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
    """Each thing a client can buy, with a box for its price and, beside it, what that price leaves with the partner."""
    seed.ensure_plans(db, user.partner_id)
    share, price = terms(db)
    mine = {pl.kind: pl for pl in db.query(Plan).filter(Plan.partner_id == user.partner_id)}
    vow = {pl.kind: pl.price_inr for pl in db.query(Plan).filter(Plan.partner_id.is_(None), Plan.active.is_(True), Plan.price_inr > 0)}
    pack = rates.get(db, "pack_size")
    rows = []
    for kind, label in choices.PLAN_KINDS:
        pl = mine.get(kind)
        rows.append(dict(kind=kind, label=label, price=pl.price_inr if pl and pl.price_inr is not None else "",
                         active=bool(pl and pl.active), n=pack if kind == "per_profile" else 1, vow=vow.get(kind)))
    return render(request, "partner_plans.html", user=user, title="Your prices", rows=rows, share=share, keep=100 - share,
                  price=price, split=ledger.split, gives=membership.gives)


@router.post("/plans")
async def plans_save(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    save_plans(await request.form(), db.query(Plan).filter(Plan.partner_id == user.partner_id).all())
    db.commit()
    return back(request, "/plans", "Prices saved.")


# ---------------------------------------------------------------- selling
def priced_plans(db, partner_id) -> list:
    order = [k for k, _ in choices.PLAN_KINDS]
    q = db.query(Plan).filter(Plan.partner_id == partner_id, Plan.active.is_(True), Plan.price_inr.isnot(None), Plan.price_inr > 0)
    return sorted(q.filter(Plan.kind.in_(order)).all(), key=lambda pl: order.index(pl.kind))


def pitches(p, link, plans, free, per) -> list:
    """Messages a partner can send as they are: (when to send it, the words)."""
    name = (p.contact_name or "").strip()
    first = name.split()[0] if name else ""
    me = name if len(first.strip(".")) < 3 else first                       # "S. Kohli" stays whole; "Sunita Kohli" is Sunita
    hello = _("Namaste. This is %(me)s from %(brand)s.", me=me, brand=p.brand_name) if me else _("Namaste from %(brand)s.", brand=p.brand_name)
    price = lambda pl: _("%(plan)s: Rs %(price)s", plan=i18n.gettext(choices.PLAN_LABEL[pl.kind]), price=f"{pl.price_inr:,}")   # noqa: E731
    prices = "\n".join(price(pl) for pl in plans)                           # what a client can ask for on their own page
    out = [(_("To someone new"),
            _("%(hello)s Our matchmaking now runs on a private site, so your name, number and photos are never public. "
              "It takes about five minutes, one question at a time. You see your first %(free)s matching profiles free, and "
              "the ones we choose for you.", hello=hello, free=free) + "\n" + link),
           (_("To a client who has started but not finished"),
            _("%(hello)s Your profile is half done. Add a photo and say what matters most to you, and you see your first %(free)s "
              "profiles straight away. It is two minutes from where you stopped.", hello=hello, free=free) + "\n" + link)]
    if plans:
        out.append((_("When their free profiles run out"),
                    _("%(hello)s You have seen your %(free)s free profiles. To see more, with photos, open your page and choose "
                      "one of these:", hello=hello, free=free) + "\n" + prices + "\n"
                    + _("Pay by UPI and it is switched on the same day. Or invite a friend from your page and %(per)s more open for free.",
                        per=per)))
    if plans:
        out.append((_("Your price list"),
                    _("%(brand)s plans", brand=p.brand_name) + "\n" + prices + "\n\n"
                    + _("Everything you pay for comes with photos and the full biodata, and income is shown only when it has been "
                        "checked. Start free:") + "\n" + link))
    return out


@router.get("/sell")
def sell(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    """Everything a partner needs to bring a client in and be paid: link, code, words and prices."""
    from .. import membership
    from ..services import qr
    p = user.partner
    share = terms(db)[0]
    link = f"{settings.public_url}/p/{p.slug}"
    plans = priced_plans(db, p.id)
    rows = [dict(label=choices.PLAN_LABEL[pl.kind], gives=membership.gives(pl.kind, 1), price=pl.price_inr,
                 vow=ledger.split(pl.price_inr, share)[0], yours=ledger.split(pl.price_inr, share)[1]) for pl in plans]
    todo = [(p.status == "active", _("Your page is not live yet"),
             _("Only you can open it until VOW approves you. Set everything up meanwhile."), "/partner/how"),
            (bool(plans), _("Price at least one plan"), _("Without a price, a client's page has nothing to ask you for."), "/partner/plans"),
            (bool(p.upi_id), _("Add your UPI ID"), _("It is shown with a pay button when a client asks for a plan."), "/partner/brand")]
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
# what a client's status means to their matchmaker: nobody is shown a profile until VOW has looked at it
CLIENT_STATUS = {"new": (N_("Being reviewed"), "warn"), "active": (N_("Live"), "good")}


def state(c):
    """A client's status as their matchmaker should read it."""
    words, tone = CLIENT_STATUS.get(c.status, (c.status, None))
    return badge(words, tone)


@router.get("/clients")
def clients(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    rows = [row([lines(link(f"/partner/clients/{c.id}", c.code), c.full_name), lines(who(c), c.current_city),
                 badge(c.income_status), state(c), link(f"/partner/clients/{c.id}#shown", i18n.gettext(visible.LABEL[visible.choice(c)])),
                 _("You added them") if c.source == "partner" else _("Your link"),
                 link(f"/partner/network?client={c.id}", _("Find matches")), dt(c.created_at)])
            for c in db.query(Profile).filter(Profile.partner_id == user.partner_id).order_by(Profile.id.desc())]
    link_ = f"{settings.public_url}/p/{user.partner.slug}/start"
    return render(request, "partner_clients.html", user=user, title="Your clients", link=link_,
                  per_day=rates.get(db, "biodata_per_day"), invite=pitches(user.partner, link_, [], rates.get(db, "free_scroll"), 0)[0][1],
                  t=table("", ["Client", "Who", "Income", "Status", "Shown", "Came via", "Network", "Joined"], rows,
                          "No clients yet. Add one, or share your page link."))


@router.get("/clients/new")
def client_new(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    return render(request, "dash_client_new.html", user=user, title="Add a client", values={}, errors={},
                  brand=resolve_brand(request, db, user.partner.slug, user), shown=visible.CHOICES, shown_explain=visible.EXPLAIN)


@router.post("/clients/new")
async def client_create(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    form_ = await request.form()
    profile, again = await create_profile(db, form_, partner_id=user.partner_id, user_id=user.id, source="partner")
    if again:
        return render(request, "dash_client_new.html", status_code=422, user=user, title="Add a client", shown=visible.CHOICES,
                      shown_explain=visible.EXPLAIN, values={**again[0], "publish": visible.clean(form_.get("publish"))}, errors=again[1],
                      brand=resolve_brand(request, db, user.partner.slug, user))
    return back(request, "/clients", _("Added %(name)s. Their code is %(code)s.", name=profile.full_name, code=profile.code))


@router.get("/clients/{pid}")
def client_view(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = db.get(Profile, pid)
    if not p or p.partner_id != user.partner_id:
        raise HTTPException(404)
    from .. import membership
    from .. import prefs as _prefs
    opened = wallet.unlocked_ids(db, user.partner_id)
    shown = [(pk, pk.candidate.partner_id == user.partner_id or pk.candidate_id in opened)
             for pk in db.query(Pick).filter(Pick.viewer_id == p.id, Pick.source == "broker").order_by(Pick.id.desc())]
    return render(request, "dash_profile.html", user=user, p=p, title=f"{p.full_name} · {p.code}",
                  wants=[_prefs.describe(c) for c in _prefs.load(p) if _prefs.is_set(c)],
                  regions=[_prefs.describe_region(r) for r in _prefs.regions(p)], base="/partner", a=membership.allowance(db, p),
                  biodata=db.query(Biodata).filter(Biodata.profile_id == p.id).first(), shown=shown,
                  publish=visible.choice(p), publish_choices=visible.CHOICES, publish_explain=visible.EXPLAIN,
                  others=db.query(Profile).filter(Profile.partner_id == user.partner_id, Profile.id != p.id).order_by(Profile.full_name).all())


def own_client(db, pid, user):
    p = db.get(Profile, pid)
    if not p or p.partner_id != user.partner_id:
        raise HTTPException(404)
    return p


@router.post("/clients/{pid}/publish")
async def client_publish(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    """How far this client's profile goes: to members and brokers with photos, without photos, or not on the app."""
    p = own_client(db, pid, user)
    p.publish = visible.clean((await request.form()).get("publish"))
    db.commit()
    said = {"photos": _("Saved. %(name)s is shown with photos.", name=p.full_name),
            "details": _("Saved. %(name)s is shown without photos.", name=p.full_name),
            "none": _("Saved. %(name)s is not on the app. Other brokers still see the details and reach you.", name=p.full_name)}
    return back(request, f"/clients/{pid}#shown", said[p.publish])


@router.get("/clients/{pid}/edit")
def client_edit(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    return edit_page(request, user, own_client(db, pid, user), "/partner")


@router.post("/clients/{pid}/edit")
async def client_edit_save(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    return await edit_save(request, db, own_client(db, pid, user), "/partner")


# ---------------------------------------------------------------- the VOW network: browse, open, request an intro
def hello(me, code) -> str:
    """The first words of a WhatsApp message from one matchmaker to another, or to VOW, about a profile."""
    return _("Namaste. This is %(brand)s. I am writing about profile %(code)s on VOW.", brand=me.brand_name, code=code)


def out(href, text):
    """A link that leaves the dashboard (WhatsApp), so it opens beside it."""
    return Markup('<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>') % (href, text)


def reach(me, broker, code):
    """Who to talk to about a profile, for a table cell: the other matchmaker with their WhatsApp, or VOW."""
    if broker:
        return lines(broker.brand_name, out(wa_link(broker.whatsapp, hello(me, code)), _("Message on WhatsApp")) if broker.whatsapp else "",
                     i18n.ltr("+" + broker.whatsapp) if broker.whatsapp else "")
    number = vow_contact()
    return lines("VOW", out(wa_link(number, hello(me, code)), _("Message on WhatsApp")) if number else "")


def network_pool(db, partner_id):
    """Everyone a partner can look at and open: active, real, and not their own client. Another broker's clients are
    in it only while that broker's page is live, and they are in it whatever that broker chose to show members:
    brokers see every profile."""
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
    return render(request, "partner_network.html", user=user, title="Find profiles", cards=cards[:120], mine=mine, shows=visible.choice,
                  for_client=for_client, looking=looking, city=city, opened=wallet.unlocked_ids(db, user.partner_id),
                  free_open=bool(for_client and membership.plan_on(for_client)),
                  balance=wallet.balance(db, user.partner_id), spendable=wallet.spendable(db, user.partner), price=terms(db)[1],
                  owner_gets=money_example(db)["owner_gets"])


@router.post("/network/{pid}/open")
async def network_open(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = network_pool(db, user.partner_id).filter(Profile.id == pid).first()
    if not p:
        raise HTTPException(404)
    if user.partner.status != "active":
        return back(request, "/network", "You can open profiles once your page is approved.", "bad")
    client = db.get(Profile, as_int((await request.form()).get("client")) or 0)       # the client they are searching for, if any
    client = client if client and client.partner_id == user.partner_id else None
    try:
        wallet.unlock(db, user.partner, p, user.id, free=bool(client and membership.plan_on(client)))
    except ValueError as exc:
        return back(request, "/wallet", str(exc), "bad")
    return back(request, f"/network/{pid}" + (f"?client={client.id}" if client else ""))


def talk(me, p) -> dict:
    """Who to message about this profile, for the page that shows it: its own broker, or VOW for someone who joined alone.
    -> name, the number as it is dialled, and a link that opens WhatsApp with the first words typed."""
    owner = p.partner if p.partner_id else None
    number = (owner.whatsapp if owner else vow_contact()) or ""
    return dict(owner=owner, name=owner.brand_name if owner else "VOW", number=number,
                link=wa_link(number, hello(me, p.code)) if number else "")


@router.get("/network/{pid}")
def network_view(pid: int, request: Request, client: int = 0, db=Depends(get_db), user=Depends(partner_required)):
    p = db.get(Profile, pid)
    if not p or pid not in wallet.unlocked_ids(db, user.partner_id):
        raise HTTPException(404)
    mine = db.query(Profile).filter(Profile.partner_id == user.partner_id).order_by(Profile.full_name).all()
    asked = db.query(IntroRequest).filter(IntroRequest.profile_id == p.id, IntroRequest.from_partner_id == user.partner_id,
                                          IntroRequest.message != BOTH_SAID_YES).order_by(IntroRequest.id.desc()).first()
    return render(request, "partner_profile.html", user=user, title=_("Profile %(code)s", code=p.code), p=p, mine=mine, asked=asked,
                  owner=p.partner if p.partner_id else None, talk=talk(user.partner, p), shows=visible.choice(p),
                  for_client=next((c for c in mine if c.id == client), None))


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
        return back(request, f"/network/{pid}", _("Request sent to %(brand)s. They ask their client and answer under Introductions.",
                                                  brand=p.partner.brand_name))
    whatsapp.ops_alert(db, f"{user.partner.brand_name} asked for an intro to {p.code} for client {client.code}")
    return back(request, f"/network/{pid}", "Request sent. VOW asks them first and comes back to you with their answer.")


@router.post("/show/{pid}")
async def show_to_client(pid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    """Put a person on a client's own page: one the matchmaker has opened in the network, or another client of theirs.
    The client sees them, with photos unless the person's own broker holds those back, and says yes or no. It does not
    use up the profiles the client may see for themselves. Nobody is shown who has not been reviewed, and another
    broker's client who is kept off the app cannot be put there at all: that is for the two brokers to talk about."""
    p = db.get(Profile, pid)
    own = bool(p and p.partner_id == user.partner_id)
    if not p or not (own or pid in wallet.unlocked_ids(db, user.partner_id)):
        raise HTTPException(404)
    here = f"/clients/{pid}" if own else f"/network/{pid}"
    client = db.get(Profile, as_int((await request.form()).get("client_id")) or 0)
    if not client or client.partner_id != user.partner_id or client.id == p.id:
        return back(request, here, "Pick which client this is for.", "bad")
    if p.status != "active":
        return back(request, here, _("This profile is still being reviewed. It can be shown once it is live."), "bad")
    if not own and not visible.on_app(p):
        return back(request, here, _("Their broker keeps this client off the app, so the profile cannot go on your client's page. "
                                     "Talk to their broker on WhatsApp."), "bad")
    pick = db.query(Pick).filter(Pick.viewer_id == client.id, Pick.candidate_id == p.id).first()
    if pick:
        pick.source = "broker"                  # they had this person as one of their own picks: now with photos
    else:
        db.add(Pick(viewer_id=client.id, candidate_id=p.id, day=track.today(), source="broker"))
    db.commit()
    if visible.sends_photos(p):
        return back(request, here, _("%(code)s is now on %(name)s's page, with photos.", code=p.code, name=client.full_name))
    return back(request, here, _("%(code)s is now on %(name)s's page, without photos.", code=p.code, name=client.full_name))


# ---------------------------------------------------------------- introductions: asked of their clients, and asked by them
def who(p) -> str:
    """"Woman, 29" in the reader's language."""
    return _("%(gender)s, %(age)s", gender=i18n.gettext(p.gender or ""), age=p.age)


def intro_summary(p) -> str:
    """One line a broker may read about someone who is not their client: no name, no number."""
    return i18n.joined(x for x in (who(p), p.current_city.split(",")[0], i18n.gettext(p.work_field or ""),
                                   i18n.gettext(p.education_degree or "")) if x)


@router.get("/intros")
def intros(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    """Two lists. Asked of their clients: a broker, a member or a visitor wants to meet one of them. Asked by them: they
    asked for someone. A match that two yeses made is in the list of whichever broker's client was said yes to first,
    and in the other broker's second list, so both see it and each has the other's WhatsApp."""
    me = user.partner
    brands = {p.id: p for p in db.query(Partner)}
    opened = wallet.unlocked_ids(db, me.id)
    done = lambda r: [act("We have introduced them", f"/partner/intros/{r.id}", status="connected")]      # noqa: E731
    incoming, outgoing = [], []
    for r in db.query(IntroRequest).filter(IntroRequest.partner_id == me.id).order_by(IntroRequest.id.desc()).limit(200):
        asker = db.query(Profile).filter(Profile.code == r.requester_code).first() if r.requester_code else None
        broker, both = brands.get(r.from_partner_id), r.message == BOTH_SAID_YES
        if broker and broker.id == me.id:
            who_asks = _("Your own client")
        elif broker:
            who_asks = reach(me, broker, r.profile.code)
        elif asker:                      # someone who joined VOW alone: VOW's team brings the two together
            who_asks = lines(_("A member of VOW"), reach(me, None, r.profile.code) if both else "")
        else:
            who_asks = _("A visitor to the map")
        acts = [act("My client says yes", f"/partner/intros/{r.id}", "good", status="approved"),
                act("Decline", f"/partner/intros/{r.id}", status="declined")] if r.status == "new" else \
            done(r) if r.status == "approved" and broker else []
        incoming.append(row([dt(r.created_at), lines(link(f"/partner/clients/{r.profile_id}", r.profile.code), r.profile.full_name),
                             who_asks, lines(intro_summary(asker), link(f"/partner/intros/{r.id}", _("See their card"))) if asker else "",
                             _("Both said yes.") if both else r.message if broker else "", badge(r.status)], acts))
    asked_by_me = db.query(IntroRequest).filter(IntroRequest.from_partner_id == me.id, func.coalesce(IntroRequest.partner_id, 0) != me.id)
    for r in asked_by_me.order_by(IntroRequest.id.desc()).limit(200):
        client = db.query(Profile).filter(Profile.code == r.requester_code).first()
        said_yes = r.status in ("approved", "connected")
        card = f"/partner/network/{r.profile_id}" if r.profile_id in opened else f"/partner/intros/{r.id}" if said_yes else ""
        outgoing.append(row([dt(r.created_at), lines(client.code, client.full_name) if client else r.requester_code,
                             lines(link(card, r.profile.code) if card else r.profile.code, intro_summary(r.profile)),
                             reach(me, brands.get(r.partner_id), r.profile.code),
                             lines(badge(r.status), _("Both said yes.") if r.message == BOTH_SAID_YES else "")],
                            done(r) if r.status == "approved" and r.partner_id else []))
    return page(request, user, "Introductions",
                intro=_("When someone wants to meet one of your clients, you ask your client and answer here. When your client "
                        "and someone else both say yes, it shows here too. Either way you get the other broker's WhatsApp, so "
                        "the two of you can bring the families together. Names and numbers of the two people stay with their "
                        "own broker."),
                tables=[table("Asked of your clients", ["When", "Your client", "Who is asking", "Their client", "Note", "Status"],
                              incoming, "Nobody has asked for one of your clients yet."),
                        table("Asked by you", ["When", "For your client", "Profile", "Looked after by", "Status"], outgoing,
                              "Open a profile under Find profiles and ask for an introduction.")])


@router.get("/intros/{rid}")
def intro_card(rid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    """The card of the person on the other side of an introduction, with no name or number. For the broker who was
    asked: the person who wants to meet their client, shown because they asked. For the broker who asked: the person
    their client wants to meet, once that person's side has said yes."""
    r = db.get(IntroRequest, rid)
    me = user.partner_id
    asker = db.query(Profile).filter(Profile.code == r.requester_code).first() if r and r.requester_code else None
    if r and r.partner_id == me and asker:
        return render(request, "partner_profile.html", user=user, title=_("Asking to meet %(code)s", code=r.profile.code), p=asker,
                      mine=[], asked=None, owner=None, request_for=r, both=r.message == BOTH_SAID_YES, talk=talk(user.partner, asker))
    if r and r.from_partner_id == me and asker and r.status in ("approved", "connected"):
        return render(request, "partner_profile.html", user=user, title=_("Profile %(code)s", code=r.profile.code), p=r.profile,
                      mine=[], asked=None, owner=r.profile.partner if r.profile.partner_id else None, matched=asker,
                      both=r.message == BOTH_SAID_YES, talk=talk(user.partner, r.profile))
    raise HTTPException(404)


@router.post("/intros/{rid}")
async def intro_answer(rid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    r, status = db.get(IntroRequest, rid), (await request.form()).get("status")
    mine = bool(r and r.partner_id == user.partner_id)                     # only the client's own broker answers for them
    theirs = bool(r and r.from_partner_id == user.partner_id)              # either broker may say the two have been introduced
    if not r or status not in ("approved", "declined", "connected") or not (mine or (theirs and status == "connected")):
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
    yes = _("Marked yes. You and %(brand)s can now see each other's WhatsApp.", brand=asker.brand_name) if asker \
        else _("Marked yes. VOW will connect the two of them.")
    return back(request, "/intros", {"approved": yes, "declined": _("Declined."), "connected": _("Marked as introduced.")}[status])


@router.get("/wallet")
def wallet_page(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = user.partner
    rows = [row([dt(e.created_at), wallet.KINDS.get(e.kind, e.kind), wallet.say(e.note), inr(e.amount_inr)])
            for e in db.query(WalletEntry).filter(WalletEntry.partner_id == p.id).order_by(WalletEntry.id.desc()).limit(300)]
    price = terms(db)[1]
    tiles = [(_("Balance"), inr(wallet.balance(db, p.id)), "#"), (_("You can spend"), inr(max(0, wallet.spendable(db, p))), "#"),
             (_("Cost per profile"), inr(price), "#"), (_("Earned from other brokers"), inr(wallet.earned(db, p.id)), "#")]
    vpa, payee = rates.text(db, "upi_id"), rates.text(db, "upi_name") or "VOW"
    forms, notice = [], ""
    if vpa:                                  # pay VOW from any UPI app, then say how much and give the reference
        pay = membership.upi_link(vpa, payee, 0, f"Wallet {p.slug}").replace("&am=0", "")
        how = Markup(escape(i18n.gettext("Pay %(payee)s at %(vpa)s from any UPI app, or point your phone camera at the code."))) % {
            "payee": Markup("<b>%s</b>") % payee, "vpa": Markup('<b class="copy" style="display:inline-block">%s</b>') % vpa}
        aside = Markup('<span class="qr">%s</span><p class="fine">%s <a class="nb" href="%s">%s</a></p>') % (
            qr.svg(pay, 4), how, pay, _("Open my UPI app"))
        forms.append(form("Add money", "/partner/wallet/topup", [
            F("amount_inr", "How much did you pay? (₹)", "number", min=100, max=500000, required=True, ui="amount", unit=_("rupees"),
              quick=[500, 1000, 2500, 5000]),
            F("reference", "UPI reference number", required=True, maxlength=80, placeholder="12 digits, from your UPI app",
              help="So we can find your payment. Your wallet goes up when we see the money, usually the same day.")],
            "I have paid", aside=aside))
    else:
        notice = _("VOW has not set where to pay yet. Message us and we will add money to your wallet by hand.")
    asked = [row([dt(t.created_at), inr(t.amount_inr), t.reference, badge("pending")])
             for t in db.query(WalletTopup).filter(WalletTopup.partner_id == p.id, WalletTopup.status == "new").order_by(WalletTopup.id.desc())]
    return page(request, user, "Wallet", tiles=tiles, forms=forms, notice=notice,
                intro=_("Opening a network profile costs %(price)s, taken from this wallet. When another broker opens one of "
                        "your clients, your part lands here: spend it on profiles, or ask us to pay it out. Your own sales are "
                        "separate: see Your sales.", price=inr(price)),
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
    return back(request, "/wallet", _("Thank you. %(amount)s goes into your wallet as soon as we see the money, usually the same day.",
                                      amount=inr(amount)))


@router.get("/sales")
def sales(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    rec = form("Record a sale", "/partner/sales", [
        F("profile_code", "Client code", placeholder="Optional"),
        F("plan_kind", "Plan", "select", options=choices.PLAN_KINDS, required=True),
        F("amount_inr", "Amount you collected (₹)", "number", min=1, required=True),
        F("method", "How", "select", options=choices.PAY_METHODS), F("reference", "Reference", placeholder="UPI ref, receipt no."),
        F("note", "Note")], "Record sale",
        intro=_("Record each payment a client makes to you. You keep %(keep)s%%; VOW's share is %(share)s%%, fixed when you record "
                "the sale. It shows as due until VOW marks it received. If the client code is given, their plan starts at once.",
                keep=100 - terms(db)[0], share=terms(db)[0]))
    q = db.query(Payment).filter(Payment.partner_id == user.partner_id)
    pid = user.partner_id
    tiles = [(_("You collected"), inr(total(db, Payment.amount_inr, Payment.partner_id == pid)), "#"),
             (_("Yours to keep"), inr(total(db, Payment.partner_share_inr, Payment.partner_id == pid)), "#"),
             (_("Due to VOW"), inr(due(db, pid)), "#")]
    return page(request, user, "Your sales", tiles=tiles, forms=[rec],
                tables=[table("", ["When", "Client", "Plan", "Collected", "You keep", "VOW's share", "How", "VOW's share is"],
                              split_rows(q, mine=True), "No sales recorded yet.")])


@router.post("/sales")
async def sale_add(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    kw, err = await read_sale(request, db, user.partner_id)
    if err:
        return back(request, "/sales", err, "bad")
    payment = ledger.record_sale(db, user_id=user.id, **kw)
    return back(request, "/sales", " ".join(x for x in (_("Sale recorded."), start_from_sale(db, payment)) if x))


# ---------------------------------------------------------------- plan requests from their clients
@router.get("/requests")
def plan_requests(request: Request, db=Depends(get_db), user=Depends(partner_required)):
    p = user.partner
    return page(request, user, "Plan requests",
                intro=_("Clients who asked for one of your plans on their page. They pay you directly. When the money has reached "
                        "you, mark it paid: the sale is recorded, you keep %(keep)s%%, and their plan starts.", keep=100 - terms(db)[0]),
                notice="" if p.upi_id else _("Your clients cannot see where to pay yet. Add your UPI ID under Your brand."),
                links=[(_("Your prices"), "/partner/plans"), (_("Your brand"), "/partner/brand")],
                tables=[table("", ["Asked", "Client", "Plan", "Amount", "UPI reference", "Status"],
                              request_rows(db.query(PlanRequest).filter(PlanRequest.partner_id == p.id), "/partner"),
                              "No client has asked for a plan yet. They can, from their own page, once your prices are set.")])


@router.post("/requests/{rid}")
async def plan_request_decide(rid: int, request: Request, db=Depends(get_db), user=Depends(partner_required)):
    msg = decide_request(db, rid, (await request.form()).get("action"), user, partner_id=user.partner_id)
    return back(request, "/requests", msg or _("That request is not open."), "ok" if msg else "bad")
