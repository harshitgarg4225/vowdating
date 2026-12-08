"""Your dashboard: profiles, income checks, intro requests, enquiries, vendors, partners, money, WhatsApp."""
import json
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import func

from .. import choices, geo, seed
from ..config import settings
from ..dash import F, act, as_int, form, page, row, table
from ..db import get_db
from ..models import (IncomeDocument, IntroRequest, Match, Partner, Payment, Plan, Profile, VasEnquiry, Vendor,
                      WhatsAppMessage, now)
from ..security import admin_required
from ..services import ledger, whatsapp
from ..ui import badge, dt, flash, inr, lines, link, render

router = APIRouter(prefix="/admin", include_in_schema=False)


def back(request, path, msg=None, kind="ok"):
    if msg:
        flash(request, msg, kind)
    return RedirectResponse("/admin" + path, status_code=303)


def who(p):
    return lines(link(f"/admin/profiles/{p.id}", p.code), p.full_name) if p else ""


@router.get("")
def overview(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    real = db.query(Profile).filter(Profile.is_demo.is_(False))
    tiles = [
        ("Profiles", real.count(), "/admin/profiles"),
        ("Income proofs to check", db.query(IncomeDocument).filter(IncomeDocument.status == "pending").count(), "/admin/income"),
        ("New intro requests", db.query(IntroRequest).filter(IntroRequest.status == "new").count(), "/admin/intros"),
        ("New service enquiries", db.query(VasEnquiry).filter(VasEnquiry.status == "new").count(), "/admin/enquiries"),
        ("Partners awaiting approval", db.query(Partner).filter(Partner.status == "pending").count(), "/admin/partners"),
        ("VOW's share so far", inr(db.query(func.coalesce(func.sum(Payment.platform_share_inr), 0)).scalar()), "/admin/payments"),
    ]
    demo = db.query(Profile).filter(Profile.is_demo.is_(True)).count() + db.query(Vendor).filter(Vendor.is_demo.is_(True)).count()
    recent = [row([dt(p.created_at), who(p), f"{p.gender}, {p.age}", p.current_city,
                   p.partner.brand_name if p.partner else "VOW", badge(p.income_status), badge(p.status)])
              for p in real.order_by(Profile.id.desc()).limit(8)]
    return page(request, user, "Overview", tiles=tiles, demo=demo,
                tables=[table("Latest profiles", ["Joined", "Profile", "Who", "City", "Brought in by", "Income", "Status"],
                              recent, "No real profiles yet. Share your link to get the first one.")])


@router.post("/demo/clear")
def demo_clear(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    return back(request, "", f"Removed {seed.clear_demo(db)} demo rows.")


# ---------------------------------------------------------------- profiles
@router.get("/profiles")
def profiles(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    rows = [row([who(p), lines(f"{p.gender}, {p.age}", badge("demo") if p.is_demo else ""), p.current_city,
                 p.partner.brand_name if p.partner else "VOW", badge(p.income_status), badge(p.status),
                 "Yes" if p.show_on_map and p.lat else "No", dt(p.created_at)])
            for p in db.query(Profile).order_by(Profile.id.desc()).limit(500)]
    return page(request, user, "Profiles", intro="Everyone in the network, newest first. Open one to review and switch it on.",
                tables=[table("", ["Profile", "Who", "City", "Brought in by", "Income", "Status", "On map", "Joined"], rows)])


@router.get("/profiles/{pid}")
def profile_view(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    p = db.get(Profile, pid)
    if not p:
        raise HTTPException(404)
    return render(request, "dash_profile.html", user=user, p=p, title=f"{p.full_name} · {p.code}", base="/admin")


@router.post("/profiles/{pid}")
async def profile_update(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    p = db.get(Profile, pid)
    if not p:
        raise HTTPException(404)
    f = await request.form()
    if f.get("status") in ("new", "active", "paused"):
        p.status = f.get("status")
    if f.get("income_status") in ("unverified", "pending", "verified", "rejected"):
        p.income_status = f.get("income_status")
    p.show_on_map = bool(f.get("show_on_map"))
    if p.lat is None:
        p.lat, p.lng = geo.pin_for(p.current_city, salt=p.code)
    db.commit()
    return back(request, f"/profiles/{pid}", "Saved.")


# ---------------------------------------------------------------- income verification
def ai_lines(doc):
    if not doc.ai_summary:
        return "Not run"
    try:
        s = json.loads(doc.ai_summary)
    except ValueError:
        return doc.ai_summary[:200]
    return lines(f"Looks like: {s.get('document_type', '?')}", f"Employer: {s.get('employer', '?')}",
                 f"Annual figure: {s.get('annual_income_lpa', '?')} LPA", f"Matches claim: {s.get('matches_claim', '?')}",
                 "Flags: " + ("; ".join(s.get("red_flags") or []) or "none"))


@router.get("/income")
def income(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    rows = []
    for d in db.query(IncomeDocument).order_by(IncomeDocument.status.desc(), IncomeDocument.id.desc()).limit(300):
        acts = [act("Approve", f"/admin/income/{d.id}", "good", action="approve"),
                act("Reject", f"/admin/income/{d.id}", "bad", action="reject"),
                act("Run AI check", f"/admin/income/{d.id}", action="ai")] if d.status == "pending" else []
        rows.append(row([who(d.profile), choices.DOC_LABEL.get(d.kind, d.kind),
                         link(f"/admin/docs/{d.id}", "Open file"),
                         f"{d.profile.annual_income_lpa or '?'} LPA", ai_lines(d), badge(d.status)], acts))
    return page(request, user, "Income checks",
                intro="Compare each proof with the income the person entered. The AI check reads the file and "
                      "summarises it; a person still makes the call.",
                tables=[table("", ["Profile", "Proof", "File", "They entered", "AI summary", "Status"], rows,
                              "No income proofs uploaded yet.")])


@router.post("/income/{doc_id}")
async def income_action(doc_id: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    d = db.get(IncomeDocument, doc_id)
    if not d:
        raise HTTPException(404)
    action = (await request.form()).get("action")
    if action == "ai":
        if not settings.anthropic_api_key:
            return back(request, "/income", "Add ANTHROPIC_API_KEY in Railway to switch the AI check on.", "bad")
        from agents import income_verifier
        try:
            income_verifier.check_document(db, d)
        except Exception as exc:  # the agent talks to an outside API; show the reason instead of a crash page
            return back(request, "/income", f"AI check failed: {type(exc).__name__}", "bad")
        return back(request, "/income", "AI summary added. Review it before you decide.")
    if action in ("approve", "reject"):
        d.status, d.reviewed_at = ("approved" if action == "approve" else "rejected"), now()
        p = d.profile
        statuses = {x.status for x in p.documents}
        p.income_status = "verified" if "approved" in statuses else "pending" if "pending" in statuses else "rejected"
        db.commit()
        if action == "approve":
            whatsapp.send_event(db, "income_verified", p.whatsapp, [p.full_name.split()[0]], name=p.full_name)
    return back(request, "/income", "Saved.")


@router.get("/docs/{doc_id}")
def doc_file(doc_id: int, db=Depends(get_db), user=Depends(admin_required)):
    d = db.get(IncomeDocument, doc_id)
    if not d or not os.path.exists(d.stored_path):
        raise HTTPException(404, "File not found on this server.")
    return FileResponse(d.stored_path, media_type=d.content_type, filename=d.filename, content_disposition_type="inline")


# ---------------------------------------------------------------- intros, enquiries, vendors
@router.get("/intros")
def intros(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    rows = [row([dt(r.created_at), who(r.profile), lines(r.requester_name, "+" + r.requester_whatsapp),
                 r.requester_code or "Not a member", r.message, badge(r.status)],
                [act(s.capitalize(), f"/admin/intros/{r.id}", status=s) for s in ("approved", "declined", "connected") if s != r.status])
            for r in db.query(IntroRequest).order_by(IntroRequest.id.desc()).limit(300)]
    return page(request, user, "Intro requests",
                intro="Ask the person on the pin first. Mark it connected once both have said yes and you have introduced them.",
                tables=[table("", ["When", "For", "From", "Their code", "Note", "Status"], rows)])


@router.post("/intros/{rid}")
async def intro_update(rid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    r, status = db.get(IntroRequest, rid), (await request.form()).get("status")
    if r and status in ("new", "approved", "declined", "connected"):
        r.status = status
        db.commit()
    return back(request, "/intros", "Saved.")


@router.get("/enquiries")
def enquiries(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    rows = [row([dt(e.created_at), choices.SERVICE_LABEL.get(e.service, e.service), e.vendor.name if e.vendor else "",
                 lines(e.name, "+" + e.whatsapp), lines(e.city, e.event_date), e.details, badge(e.status)],
                [act(s.capitalize(), f"/admin/enquiries/{e.id}", status=s) for s in ("contacted", "closed") if s != e.status])
            for e in db.query(VasEnquiry).order_by(VasEnquiry.id.desc()).limit(300)]
    return page(request, user, "Service enquiries",
                tables=[table("", ["When", "Service", "Vendor", "From", "City and date", "Details", "Status"], rows)])


@router.post("/enquiries/{eid}")
async def enquiry_update(eid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    e, status = db.get(VasEnquiry, eid), (await request.form()).get("status")
    if e and status in ("new", "contacted", "closed"):
        e.status = status
        db.commit()
    return back(request, "/enquiries", "Saved.")


@router.get("/vendors")
def vendors(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    rows = [row([lines(v.name, badge("demo") if v.is_demo else ""), choices.VENDOR_LABEL.get(v.category, v.category),
                 v.city, inr(v.price_from_inr), v.about, "On map" if v.active and v.lat else "Hidden"],
                [act("Hide" if v.active else "Show", f"/admin/vendors/{v.id}/toggle")])
            for v in db.query(Vendor).order_by(Vendor.id.desc())]
    add = form("Add a wedding service", "/admin/vendors", [
        F("name", "Name", required=True), F("category", "Type", "select", options=choices.VENDOR_CATEGORIES, required=True),
        F("city", "City", required=True, help="Used to place the pin."), F("price_from_inr", "Price from (₹)", "number", min=0),
        F("phone", "Phone (private)", "tel"), F("about", "One line about them")], "Add service")
    return page(request, user, "Wedding services", intro="Pandits, singers and sufi groups shown as gold pins on the map. "
                "Their phone number stays private; people enquire through you.", forms=[add],
                tables=[table("", ["Name", "Type", "City", "From", "About", "Map"], rows)])


@router.post("/vendors")
async def vendor_add(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    f = await request.form()
    name, cat, city = (f.get("name") or "").strip(), f.get("category"), (f.get("city") or "").strip()
    if not name or cat not in choices.VENDOR_LABEL or not city:
        return back(request, "/vendors", "Name, type and city are needed.", "bad")
    v = Vendor(name=name[:120], category=cat, city=city[:80], about=(f.get("about") or "")[:300],
               phone=(f.get("phone") or "")[:20], price_from_inr=as_int(f.get("price_from_inr"), 0))
    v.lat, v.lng = geo.pin_for(city, salt=name)
    db.add(v)
    db.commit()
    return back(request, "/vendors", "Added." if v.lat else "Added, but we do not know that city yet, so there is no pin.")


@router.post("/vendors/{vid}/toggle")
def vendor_toggle(vid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    v = db.get(Vendor, vid)
    if v:
        v.active = not v.active
        db.commit()
    return back(request, "/vendors")


# ---------------------------------------------------------------- partners and plans
@router.get("/partners")
def partners(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    rows = []
    for p in db.query(Partner).order_by(Partner.id.desc()):
        clients = db.query(Profile).filter(Profile.partner_id == p.id).count()
        sales = db.query(func.coalesce(func.sum(Payment.amount_inr), 0)).filter(Payment.partner_id == p.id).scalar()
        acts = [act("Approve", f"/admin/partners/{p.id}", "good", status="active")] if p.status != "active" else []
        if p.status != "suspended":
            acts.append(act("Suspend", f"/admin/partners/{p.id}", "bad", status="suspended"))
        rows.append(row([lines(link(f"/p/{p.slug}", p.brand_name), f"/p/{p.slug}"),
                         lines(p.contact_name, "+" + p.whatsapp, p.email), p.city, clients, inr(sales), badge(p.status)], acts))
    return page(request, user, "Partners",
                intro=f"Middlemen who run VOW under their own brand. They keep {100 - settings.platform_share_pct}% of what "
                      f"they collect; VOW keeps {settings.platform_share_pct}%. Send them to /partners to apply.",
                tables=[table("", ["Brand", "Contact", "City", "Clients", "Sales", "Status"], rows, "No partners yet.")])


@router.post("/partners/{pid}")
async def partner_update(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    p, status = db.get(Partner, pid), (await request.form()).get("status")
    if p and status in ("pending", "active", "suspended"):
        was, p.status = p.status, status
        db.commit()
        if status == "active" and was != "active":
            whatsapp.send_event(db, "partner_approved", p.whatsapp,
                                [p.contact_name.split()[0] if p.contact_name else p.brand_name,
                                 f"https://{settings.base_domain}/p/{p.slug}"], name=p.contact_name)
    return back(request, "/partners", "Saved.")


def plan_fields(plans):
    by = {p.kind: p for p in plans}
    fields, values = [], {}
    for kind, label in choices.PLAN_KINDS:
        fields += [F(f"price_{kind}", f"{label} price (₹)", "number", min=0), F(f"active_{kind}", f"Offer {label.lower()}", "checkbox")]
        values[f"price_{kind}"] = by[kind].price_inr if kind in by and by[kind].price_inr is not None else ""
        values[f"active_{kind}"] = bool(kind in by and by[kind].active)
    return fields, values


def save_plans(f, plans):
    for p in plans:
        price = as_int(f.get(f"price_{p.kind}"), 0, 10_000_000)
        p.price_inr = price
        p.active = bool(f.get(f"active_{p.kind}")) and price is not None


@router.get("/plans")
def plans(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    seed.ensure_plans(db)
    fields, values = plan_fields(db.query(Plan).filter(Plan.partner_id.is_(None)).all())
    return page(request, user, "VOW's plans", intro="Prices for people who join VOW directly. Only ticked plans with a "
                "price show on the site. Partners set their own on their dashboard.",
                forms=[form("", "/admin/plans", fields, "Save plans", values)])


@router.post("/plans")
async def plans_save(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    save_plans(await request.form(), db.query(Plan).filter(Plan.partner_id.is_(None)).all())
    db.commit()
    return back(request, "/plans", "Plans saved.")


# ---------------------------------------------------------------- payments
def payment_rows(db, q, action_base=None):
    rows = []
    for p in q.order_by(Payment.id.desc()).limit(300):
        due = p.partner_id and not p.settled
        acts = [act("Mark share received", f"{action_base}/{p.id}/settle", "good")] if (action_base and due) else []
        rows.append(row([dt(p.created_at), p.partner.brand_name if p.partner else "VOW direct",
                         p.profile.code if p.profile else "", choices.PLAN_LABEL.get(p.plan_kind, p.plan_kind),
                         inr(p.amount_inr), inr(p.platform_share_inr), inr(p.partner_share_inr),
                         lines(p.method, p.reference), badge("due" if due else "settled")], acts))
    return rows


PAY_COLUMNS = ["When", "Sold by", "Profile", "Plan", "Collected", "VOW's share", "Partner's share", "How", "Share status"]


@router.get("/payments")
def payments(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    total = lambda col, *flt: db.query(func.coalesce(func.sum(col), 0)).filter(*flt).scalar()  # noqa: E731
    tiles = [("Collected", inr(total(Payment.amount_inr)), "#"), ("VOW's share", inr(total(Payment.platform_share_inr)), "#"),
             ("Partners' share", inr(total(Payment.partner_share_inr)), "#"),
             ("Still due from partners", inr(total(Payment.platform_share_inr, Payment.settled.is_(False))), "#")]
    sellers = [("", "VOW direct")] + [(str(p.id), p.brand_name) for p in db.query(Partner).filter(Partner.status == "active")]
    rec = form("Record a payment", "/admin/payments", [
        F("partner_id", "Sold by", "select", options=sellers, keep_blank=True),
        F("profile_code", "Profile code", placeholder="Optional"),
        F("plan_kind", "Plan", "select", options=choices.PLAN_KINDS, required=True),
        F("amount_inr", "Amount collected (₹)", "number", min=1, required=True),
        F("method", "How", "select", options=choices.PAY_METHODS), F("reference", "Reference", placeholder="UPI ref, receipt no."),
        F("note", "Note")], "Record payment",
        intro=f"A partner sale is split {settings.platform_share_pct}/{100 - settings.platform_share_pct} (VOW/partner). "
              "A direct sale is all VOW's.")
    return page(request, user, "Payments", tiles=tiles, forms=[rec],
                tables=[table("Ledger", PAY_COLUMNS, payment_rows(db, db.query(Payment), "/admin/payments"), "No payments recorded yet.")])


async def read_payment(request, db, partner_id):
    """-> kwargs for ledger.record_payment, or a message when the form is wrong."""
    f = await request.form()
    amount = as_int(f.get("amount_inr"), 1, 100_000_000)
    if f.get("plan_kind") not in choices.PLAN_LABEL or amount is None:
        return None, "Pick a plan and enter the amount collected."
    profile = None
    code = (f.get("profile_code") or "").strip().upper()
    if code:
        profile = db.query(Profile).filter(Profile.code == code).first()
        if not profile or (partner_id and profile.partner_id != partner_id):
            return None, "No profile with that code" + (" among your clients." if partner_id else ".")
    return dict(partner_id=partner_id, profile_id=profile.id if profile else None, plan_kind=f.get("plan_kind"),
                amount_inr=amount, method=f.get("method") or "", reference=f.get("reference") or "", note=f.get("note") or ""), None


@router.post("/payments")
async def payment_add(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    pid = as_int((await request.form()).get("partner_id"))
    if pid and not db.get(Partner, pid):
        return back(request, "/payments", "Unknown partner.", "bad")
    kw, err = await read_payment(request, db, pid)
    if err:
        return back(request, "/payments", err, "bad")
    p = ledger.record_payment(db, user_id=user.id, **kw)
    return back(request, "/payments", f"Recorded. VOW's share {inr(p.platform_share_inr)}, partner's share {inr(p.partner_share_inr)}.")


@router.post("/payments/{pay_id}/settle")
def payment_settle(pay_id: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    p = db.get(Payment, pay_id)
    if p:
        p.settled = True
        db.commit()
    return back(request, "/payments", "Marked as received.")


# ---------------------------------------------------------------- matches (agents/matchmaker.py)
@router.get("/matches")
def matches(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    rows = [row([lines(who(m.a), "and"), who(m.b), m.score, m.note, badge(m.status)],
                [act(s.capitalize(), f"/admin/matches/{m.id}", status=s) for s in ("sent", "accepted", "declined") if s != m.status])
            for m in db.query(Match).order_by(Match.status.desc(), Match.score.desc()).limit(300)]
    run = form("", "/admin/matches/run", [F("top", "Suggestions per person", "number", min=1, max=10)], "Suggest matches",
               {"top": 3}, "Runs the matchmaker agent over active profiles. It proposes pairs with reasons; you decide what to send."
               + ("" if settings.anthropic_api_key else " Add ANTHROPIC_API_KEY for a written note on each pair."))
    return page(request, user, "Matches", forms=[run],
                tables=[table("Suggested pairs", ["Person", "Match", "Score", "Why", "Status"], rows, "No suggestions yet.")])


@router.post("/matches/run")
async def matches_run(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    from agents import matchmaker
    top = as_int((await request.form()).get("top"), 1, 10) or 3
    made = matchmaker.run(db, top=top, use_llm=bool(settings.anthropic_api_key))
    return back(request, "/matches", f"{made} new suggestions.")


@router.post("/matches/{mid}")
async def match_update(mid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    m, status = db.get(Match, mid), (await request.form()).get("status")
    if m and status in ("proposed", "sent", "accepted", "declined"):
        m.status = status
        db.commit()
    return back(request, "/matches", "Saved.")


# ---------------------------------------------------------------- whatsapp
@router.get("/whatsapp")
def wa(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    ready = whatsapp.configured()
    tiles = [("Provider", settings.wa_provider or "Not chosen", "#"), ("Sending", "On" if ready else "Off", "#"),
             ("Alerts go to", settings.ops_whatsapp or "Not set", "#")]
    events = [row([k, desc, settings.wa_template(k) or badge("not mapped", "warn"), f"WA_TEMPLATE_{k.upper()}"])
              for k, desc in whatsapp.EVENTS.items()]
    test = form("Send a test", "/admin/whatsapp/test", [
        F("number", "WhatsApp number", "tel", required=True), F("event", "Event", "select", options=list(whatsapp.EVENTS), required=True),
        F("params", "Template values", placeholder="Comma separated, e.g. Asha, AB12CD34")], "Send test")
    log = [row([dt(m.created_at), "Out" if m.direction == "out" else "In", m.number, m.template, m.body[:160], badge(m.status)])
           for m in db.query(WhatsAppMessage).order_by(WhatsAppMessage.id.desc()).limit(60)]
    return page(request, user, "WhatsApp",
                intro="Set WHATSAPP_PROVIDER to interakt, aisensy or gupshup in Railway, add that provider's key, then map "
                      "each event below to an approved template. Until then every message is logged here as skipped.",
                tiles=tiles, forms=[test],
                tables=[table("Events and templates", ["Event", "What it sends", "Your template", "Railway variable"], events),
                        table("Message log", ["When", "Dir", "Number", "Template", "Values", "Status"], log, "No messages yet.")])


@router.post("/whatsapp/test")
async def wa_test(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    f = await request.form()
    event = f.get("event") if f.get("event") in whatsapp.EVENTS else "ops_alert"
    params = [x.strip() for x in (f.get("params") or "").split(",") if x.strip()]
    m = whatsapp.send_event(db, event, f.get("number") or "", params)
    return back(request, "/whatsapp", f"Result: {m.status}", "ok" if m.status == "sent" else "bad")
