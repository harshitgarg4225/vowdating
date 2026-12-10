"""Your dashboard: profiles, income checks, intro requests, enquiries, vendors, partners, money, WhatsApp,
the engines, the growth funnel with its experiments, and the shared memory."""
import json
import os
import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import func

from .. import choices, geo, i18n, membership, memory, seed, track, vas
from ..config import settings
from ..dash import F, act, as_int, form, page, row, table, theirs
from ..db import get_db
from ..models import (BOTH_SAID_YES, AiCall, Biodata, ErrorLog, Experiment, IncomeDocument, IntroRequest, JobRun, Match, Note, Partner, Payment, Pick,
                      Plan, PlanRequest, Profile, Report, Unlock, User, VasEnquiry, Vendor, WalletEntry, WalletTopup, WhatsAppMessage, now)
from ..security import admin_required
from ..services import ledger, rates, wallet, whatsapp
from ..ui import badge, dt, flash, inr, lines, link, render

router = APIRouter(prefix="/admin", include_in_schema=False)


def back(request, path, msg=None, kind="ok"):
    if msg:
        flash(request, msg, kind)
    return RedirectResponse("/admin" + path, status_code=303)


def total(db, column, *where):
    return db.query(func.coalesce(func.sum(column), 0)).filter(*where).scalar()


def money_in(db):
    """Everything VOW has actually been paid: its own sales, its share of partner sales once
    received, and what partners put into their wallets."""
    return (total(db, Payment.amount_inr, Payment.partner_id.is_(None))
            + total(db, Payment.platform_share_inr, Payment.partner_id.isnot(None), Payment.settled.is_(True))
            + total(db, WalletEntry.amount_inr, WalletEntry.kind == "topup"))


def due(db, partner_id=None):
    """What partners still owe on their sales: VOW's share, plus any part that belongs to another broker and
    passes through VOW."""
    where = [Payment.partner_id.isnot(None), Payment.settled.is_(False)]
    if partner_id:
        where.append(Payment.partner_id == partner_id)
    return total(db, Payment.platform_share_inr + func.coalesce(Payment.co_share_inr, 0), *where)


def who(p):
    return lines(link(f"/admin/profiles/{p.id}", p.code), p.full_name) if p else ""


@router.get("")
def overview(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    real = db.query(Profile).filter(Profile.is_demo.is_(False))
    tiles = [
        ("Profiles", real.count(), "/admin/profiles"),
        ("Income proofs to check", db.query(IncomeDocument).filter(IncomeDocument.status == "pending").count(), "/admin/income"),
        ("New intro requests", db.query(IntroRequest).filter(IntroRequest.status == "new").count(), "/admin/intros"),
        ("Plan requests to confirm", db.query(PlanRequest).filter(PlanRequest.status == "new", PlanRequest.partner_id.is_(None)).count(),
         "/admin/requests"),
        ("Service requests to price", db.query(VasEnquiry).filter(VasEnquiry.status.in_(("new", "contacted"))).count(),
         "/admin/enquiries"),
        ("Partners awaiting approval", db.query(Partner).filter(Partner.status == "pending").count(), "/admin/partners"),
        ("Asked for their link again", real.filter(Profile.link_asked_at.isnot(None)).count(), "/admin/profiles?asked=1"),
        ("Reports to look at", db.query(Report).filter(Report.status == "new").count(), "/admin/reports"),
        ("Asked to be deleted", real.filter(Profile.delete_asked_at.isnot(None), Profile.status != "deleted").count(),
         "/admin/profiles?leaving=1"),
        ("Picks sent today", db.query(Pick).filter(Pick.day == now().date()).count(), "/admin/engines"),
        ("Money in", inr(money_in(db)), "/admin/payments"),
        ("Due from partners", inr(due(db)), "/admin/payments"),
        ("Joined this week", track.total(db, "joined", 7), "/admin/growth"),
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
def profiles(request: Request, asked: int = 0, leaving: int = 0, db=Depends(get_db), user=Depends(admin_required)):
    q = db.query(Profile)
    if asked:
        q = q.filter(Profile.link_asked_at.isnot(None))
    if leaving:
        q = q.filter(Profile.delete_asked_at.isnot(None), Profile.status != "deleted")
    rows = [row([who(p), lines(f"{p.gender}, {p.age}", badge("demo") if p.is_demo else ""), p.current_city,
                 p.partner.brand_name if p.partner else "VOW", badge(p.income_status),
                 lines(badge(p.status), badge("wants their link", "warn") if p.link_asked_at else "",
                       badge("asked to be deleted", "bad") if p.delete_asked_at and p.status != "deleted" else ""),
                 "Yes" if p.show_on_map and p.lat else "No", dt(p.created_at)])
            for p in q.order_by(Profile.id.desc()).limit(500)]
    if leaving:
        return page(request, user, "Asked to be deleted", links=[("All profiles", "/admin/profiles")],
                    intro="Each is hidden from everyone already. Open one and delete it for good.",
                    tables=[table("", ["Profile", "Who", "City", "Brought in by", "Income", "Status", "On map", "Joined"], rows,
                                  empty="Nobody is waiting to be deleted.")])
    if asked:
        return page(request, user, "Asked for their link again", links=[("All profiles", "/admin/profiles")],
                    intro="These members could not get in and asked for their private link. Open each one and tap "
                          "Send them their link.",
                    tables=[table("", ["Profile", "Who", "City", "Brought in by", "Income", "Status", "On map", "Joined"], rows,
                                  empty="Nobody is waiting for their link.")])
    return page(request, user, "Profiles", intro="Everyone in the network, newest first. Open one to review and switch it on.",
                tables=[table("", ["Profile", "Who", "City", "Brought in by", "Income", "Status", "On map", "Joined"], rows)])


@router.get("/profiles/{pid}")
def profile_view(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    p = db.get(Profile, pid)
    if not p:
        raise HTTPException(404)
    from .. import prefs as _prefs
    from .. import visible
    return render(request, "dash_profile.html", user=user, p=p, title=f"{p.full_name} · {p.code}",
                  wants=[_prefs.describe(c) for c in _prefs.load(p) if _prefs.is_set(c)], shown_as_label=visible.LABEL[visible.choice(p)],
                  regions=[_prefs.describe_region(r) for r in _prefs.regions(p)], base="/admin", a=membership.allowance(db, p),
                  biodata=db.query(Biodata).filter(Biodata.profile_id == p.id).first())


# the whole biodata as one form, for the team or the client's own partner to correct. A number is not
# demanded here: a profile made from a biodata may not have one yet.
EDIT_FIELDS = [theirs({**f, "required": False} if f["name"] == "whatsapp" else f) for f in choices.PROFILE_FIELDS]


def edit_page(request, user, p, base):
    back_to = f"{base}/{'profiles' if base == '/admin' else 'clients'}/{p.id}"
    return page(request, user, i18n._("Edit %(name)s", name=p.full_name), links=[(i18n._("Back without saving"), back_to)],
                intro="Correct anything that is wrong. The person's own answers on their page change the same details.",
                forms=[form("", back_to + "/edit", EDIT_FIELDS, "Save details", {f["name"]: getattr(p, f["name"]) for f in EDIT_FIELDS})])


async def edit_save(request, db, p, base):
    """Apply an edit of the whole profile. -> a redirect, with what went wrong if anything did."""
    from ..forms import age_error, parse_fields
    values, errors = parse_fields(await request.form(), EDIT_FIELDS)
    if values.get("dob") and age_error(values["dob"], values.get("gender")):
        errors["dob"] = age_error(values["dob"], values.get("gender"))
    where = f"/{'profiles' if base == '/admin' else 'clients'}/{p.id}"
    if errors:
        flash(request, i18n._("Not saved.") + " " + " ".join(i18n.gettext(e) for e in dict.fromkeys(errors.values())), "bad")
        return RedirectResponse(base + where + "/edit", status_code=303)
    moved = values["current_city"] != p.current_city
    for name, value in values.items():
        setattr(p, name, value)
    if moved or p.lat is None:
        p.lat, p.lng = geo.pin_for(p.current_city, salt=p.code)
    db.commit()
    flash(request, "Details saved.")
    return RedirectResponse(base + where, status_code=303)


@router.get("/profiles/{pid}/edit")
def profile_edit(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    p = db.get(Profile, pid)
    if not p:
        raise HTTPException(404)
    return edit_page(request, user, p, "/admin")


@router.post("/profiles/{pid}/edit")
async def profile_edit_save(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    p = db.get(Profile, pid)
    if not p:
        raise HTTPException(404)
    return await edit_save(request, db, p, "/admin")


@router.post("/profiles/{pid}/grant")
async def profile_grant(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    """Give a member more profiles without a sale: a goodwill top-up, or to fix a mistake."""
    p = db.get(Profile, pid)
    n = as_int((await request.form()).get("profiles"), 1, 500)
    if not p or n is None:
        return back(request, f"/profiles/{pid}", "Enter how many profiles to add, 1 to 500.", "bad")
    membership.start(db, p, "per_profile", n)
    return back(request, f"/profiles/{pid}", f"Added {n} profiles. They now have {membership.allowance(db, p)['left']} left.")


@router.post("/profiles/{pid}")
async def profile_update(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    p = db.get(Profile, pid)
    if not p:
        raise HTTPException(404)
    f = await request.form()
    if f.get("status") in ("new", "active", "paused") and f.get("status") != p.status:
        p.status, p.paused_from = f.get("status"), ""      # paused by the team: "still looking" sends them back to review
    if f.get("income_status") in ("unverified", "pending", "verified", "rejected"):
        p.income_status = f.get("income_status")
    p.show_on_map = bool(f.get("show_on_map"))
    if p.lat is None:
        p.lat, p.lng = geo.pin_for(p.current_city, salt=p.code)
    db.commit()
    return back(request, f"/profiles/{pid}", "Saved.")


@router.post("/profiles/{pid}/erase")
async def profile_erase(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    """Delete a person for good (services/erase.py). Typing their code is the confirmation: it cannot be undone."""
    from ..services import erase
    p = db.get(Profile, pid)
    if not p or p.status == "deleted":
        raise HTTPException(404)
    if ((await request.form()).get("code") or "").strip().upper() != p.code:
        return back(request, f"/profiles/{pid}", "Nothing was deleted. Type their code exactly to confirm.", "bad")
    return back(request, "/profiles", erase.erase(db, p))


# ---------------------------------------------------------------- reports from members
@router.get("/reports")
def reports(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    rows = []
    for r in db.query(Report).order_by(Report.id.desc()).limit(300):
        before = db.query(Report).filter(Report.profile_id == r.profile_id).count()
        acts = [act("Pause the profile", f"/admin/reports/{r.id}", "bad", action="pause"),
                act("Nothing to do", f"/admin/reports/{r.id}", action="dismiss")] if r.status == "new" else []
        rows.append(row([dt(r.created_at), who(r.profile), lines(r.reason, r.note), who(r.reporter),
                         f"{before} in all" if before > 1 else "First one", badge(r.status)], acts))
    return page(request, user, "Reports",
                intro="A member said something is wrong with a profile they were shown. The two are already kept apart. "
                      "Look at the profile, then pause it or leave it.",
                tables=[table("", ["When", "About", "What they said", "From", "Reports about this profile", "Status"], rows,
                              empty="No reports. They come from the link under every profile a member is shown.")])


@router.post("/reports/{rid}")
async def report_decide(rid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    r, action = db.get(Report, rid), (await request.form()).get("action")
    if not r or r.status != "new" or action not in ("pause", "dismiss"):
        return back(request, "/reports", "That report is already decided.", "bad")
    r.status, r.decided_at = ("actioned" if action == "pause" else "dismissed"), now()
    if action == "pause" and r.profile.status != "paused":
        r.profile.paused_from, r.profile.status = "", "paused"          # paused by the team: coming back goes through review
    db.commit()
    return back(request, "/reports", f"{r.profile.code} is paused and hidden." if action == "pause" else "Left as it is.")


@router.post("/profiles/{pid}/link-sent")
def profile_link_sent(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    """They asked for their link again and you have sent it by hand."""
    p = db.get(Profile, pid)
    if not p:
        raise HTTPException(404)
    p.link_asked_at = None
    db.commit()
    return back(request, f"/profiles/{pid}", "Noted.")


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
            whatsapp.send_event(db, "income_verified", p.whatsapp, [p.first_name], name=p.full_name)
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
    brands = {p.id: p.brand_name for p in db.query(Partner)}
    rows = [row([dt(r.created_at), who(r.profile), lines(r.requester_name, "+" + r.requester_whatsapp),
                 r.requester_code or "Not a member",
                 lines(brands.get(r.partner_id, "VOW"),
                       ("both said yes; the other person is with " if r.message == BOTH_SAID_YES else "asked by ") + brands[r.from_partner_id]
                       if r.from_partner_id in brands else ""),
                 r.message, badge(r.status)],
                [act(s.capitalize(), f"/admin/intros/{r.id}", status=s) for s in ("approved", "declined", "connected") if s != r.status])
            for r in db.query(IntroRequest).order_by(IntroRequest.id.desc()).limit(300)]
    return page(request, user, "Introductions",
                intro="Ask the person on the pin first. Mark it connected once both have said yes and you have introduced them. "
                      "When the person is a broker's client, that broker also sees the request and asks their client.",
                tables=[table("", ["When", "For", "From", "Their code", "Looked after by", "Note", "Status"], rows)])


@router.post("/intros/{rid}")
async def intro_update(rid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    r, status = db.get(IntroRequest, rid), (await request.form()).get("status")
    if r and status in ("new", "approved", "declined", "connected"):
        r.status = status
        db.commit()
    return back(request, "/intros", "Saved.")


SERVICE_TONE = {"new": "warn", "contacted": "warn", "quoted": "", "booked": "good", "done": "muted", "closed": "muted"}


def asked_by(e):
    return lines(link(f"/admin/profiles/{e.profile_id}", e.profile.code), e.name) if e.profile else lines(e.name, "+" + (e.whatsapp or ""))


@router.get("/enquiries")
def enquiries(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    """Requests for wedding services (app/vas.py): answer each with a price, then mark it paid when the money is in."""
    rows = []
    for e in db.query(VasEnquiry).order_by(VasEnquiry.id.desc()).limit(300):
        price = lines(inr(e.quote_inr), f"Says paid: {e.reference}" if e.reference and e.status == "quoted" else "") if e.quote_inr else ""
        rows.append(row([dt(e.created_at), link(f"/admin/enquiries/{e.id}", choices.SERVICE_LABEL.get(e.service, e.service)), asked_by(e),
                         lines(vas.summary(e), e.vendor.name if e.vendor else "", (e.details or "")[:160]), price,
                         badge(vas.WORDS.get(e.status, e.status), SERVICE_TONE.get(e.status, ""))]))
    waiting = db.query(VasEnquiry).filter(VasEnquiry.status.in_(("new", "contacted"))).count()
    to_check = db.query(VasEnquiry).filter(VasEnquiry.status == "quoted", VasEnquiry.reference != "", VasEnquiry.reference.isnot(None)).count()
    return page(request, user, "Service requests",
                intro="Open a request, send a price, and mark it paid when the money reaches you. A member watches each step on their page.",
                tiles=[("Waiting for a price", waiting, "#"), ("Say they have paid", to_check, "#"),
                       ("Booked", db.query(VasEnquiry).filter(VasEnquiry.status == "booked").count(), "#")],
                tables=[table("", ["When", "Service", "From", "What they asked for", "Price", "Where it stands"], rows,
                              empty="No requests yet. They arrive from the Wedding services pages.")])


@router.get("/enquiries/{eid}")
def enquiry_view(eid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    e = db.get(VasEnquiry, eid)
    if not e:
        raise HTTPException(404)
    title = choices.SERVICE_LABEL.get(e.service, e.service)
    about = f"About {e.about.code} ({e.about.gender}, {e.about.age}, {e.about.current_city})" if e.about else ""
    facts = [row([asked_by(e), lines(about, *[f"{q} {a}" for q, a in vas.answers(e).items()], vas.summary(e) if e.service in vas.EVENT else "",
                                     f"About the listing: {e.vendor.name}" if e.vendor else ""),
                  e.details or "", lines(inr(e.quote_inr), e.quote_note, f"Says paid, reference {e.reference}" if e.reference else "")
                  if e.quote_inr else "Not sent yet", badge(vas.WORDS.get(e.status, e.status), SERVICE_TONE.get(e.status, ""))],
                 ([act("Mark paid and booked", f"/admin/enquiries/{e.id}", "good", status="booked")] if e.status == "quoted" else [])
                 + ([act("In touch", f"/admin/enquiries/{e.id}", status="contacted")] if e.status == "new" else [])
                 + ([act("Mark done", f"/admin/enquiries/{e.id}", status="done")] if e.status == "booked" else [])
                 + ([act("Close", f"/admin/enquiries/{e.id}", status="closed")] if e.status in vas.OPEN else []))]
    forms = []
    if e.status in ("new", "contacted", "quoted"):
        forms.append(form("Change the price" if e.status == "quoted" else "Send a price", f"/admin/enquiries/{e.id}", [
            F("quote_inr", "Price (₹)", "number", min=1, required=True),
            F("quote_note", "What it covers", "textarea", maxlength=300,
              help="Who will come, what is included, anything they should know. They read this with the price.")],
            "Send the price", {"quote_inr": e.quote_inr or "", "quote_note": e.quote_note or ""},
            intro="They get it on WhatsApp. A member also sees it on their page, with a button to pay "
                  + (f"{rates.text(db, 'upi_id')} by UPI." if rates.text(db, "upi_id") else
                     "you by UPI once you add your UPI ID under Prices and limits.")))
    return page(request, user, f"{title}, asked {dt(e.created_at)}", links=[("All service enquiries", "/admin/enquiries")],
                top_tables=[table("", ["From", "What they asked for", "In their words", "Price", "Where it stands"], facts)], forms=forms)


@router.post("/enquiries/{eid}")
async def enquiry_update(eid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    e, f = db.get(VasEnquiry, eid), await request.form()
    if not e:
        raise HTTPException(404)
    status, here = f.get("status"), f"/enquiries/{eid}"
    if status is None:                                              # the price form
        amount = as_int(f.get("quote_inr"), 1, 10_000_000)
        if amount is None or not vas.quote(db, e, amount, f.get("quote_note") or "", vas.link_for(e)):
            return back(request, here, "Enter a price in whole rupees.", "bad")
        return back(request, here, f"Price sent: {inr(amount)}.")
    if status == "booked":
        if not vas.book(db, e, user.id):
            return back(request, here, "Send a price first.", "bad")
        return back(request, here, f"Recorded {inr(e.quote_inr)} under Payments and marked it booked. They have been told.")
    if status in ("contacted", "done", "closed"):
        e.status, e.decided_at = status, now()
        db.commit()
    return back(request, here, "Saved.")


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
    return page(request, user, "Wedding services", intro="Pandits, singers and sufi groups shown as diamond pins on the map. "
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
        opened = db.query(Unlock).filter(Unlock.partner_id == p.id).count()
        acts = [act("Approve", f"/admin/partners/{p.id}", "good", status="active")] if p.status != "active" else []
        if p.status != "suspended":
            acts.append(act("Suspend", f"/admin/partners/{p.id}", "bad", status="suspended"))
        acts.append(act("Password link", f"/admin/partners/{p.id}/reset"))
        rows.append(row([lines(link(f"/p/{p.slug}", p.brand_name), f"/p/{p.slug}"),
                         lines(p.contact_name, "+" + p.whatsapp, p.email), p.city, clients,
                         inr(total(db, Payment.amount_inr, Payment.partner_id == p.id)), inr(due(db, p.id)), opened,
                         inr(wallet.balance(db, p.id)), badge(p.status)], acts))
    share, price = rates.get(db, "platform_share_pct"), rates.get(db, "unlock_price_inr")
    return page(request, user, "Partners",
                intro=f"Matchmakers who run VOW under their own brand and set their own prices. Of what they collect, "
                      f"{share}% is yours and {100 - share}% is theirs. On top of that, each network profile they open costs "
                      f"them {inr(price)} from their wallet. Send them to /partners to apply.",
                links=[("Partner wallets", "/admin/wallets"), ("Change prices and shares", "/admin/rates")],
                tables=[table("", ["Brand", "Contact", "City", "Clients", "Their sales", "Due to you", "Profiles opened", "Wallet", "Status"],
                              rows, "No partners yet.")])


@router.post("/partners/{pid}")
async def partner_update(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    p, status = db.get(Partner, pid), (await request.form()).get("status")
    if p and status in ("pending", "active", "suspended"):
        was, p.status = p.status, status
        db.commit()
        if status == "active" and was != "active":
            whatsapp.send_event(db, "partner_approved", p.whatsapp,
                                [p.contact_name.split()[0] if p.contact_name else p.brand_name,
                                 f"{settings.public_url}/p/{p.slug}"], name=p.contact_name)
    return back(request, "/partners", "Saved.")


@router.post("/partners/{pid}/reset")
def partner_reset(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    """Make a link that lets a partner choose a new password. You send it to them yourself."""
    from .auth import RESET_HOURS, reset_link
    login = db.query(User).filter(User.partner_id == pid, User.role == "partner").first()
    if not login:
        return back(request, "/partners", "That partner has no login.", "bad")
    return back(request, "/partners", f"Send this to {login.email}. It works once, within {RESET_HOURS} hours: {reset_link(login)}")


def plan_fields(plans):
    by = {p.kind: p for p in plans}
    fields, values = [], {}
    for kind, label in choices.PLAN_KINDS:
        said = i18n.gettext(label)
        fields += [F(f"price_{kind}", i18n._("%(plan)s price (₹)", plan=said), "number", min=0),
                   F(f"active_{kind}", i18n._("Offer %(plan)s", plan=said.lower()), "checkbox")]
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


# ---------------------------------------------------------------- plan requests: a member asked, the seller confirms the money
def request_rows(q, base, show_seller=False):
    """Rows for the plan-request table. `base` is /admin or /partner; the same table serves both."""
    rows = []
    for r in q.order_by(PlanRequest.status != "new", PlanRequest.id.desc()).limit(300):
        label = i18n.gettext(choices.PLAN_LABEL.get(r.plan_kind, r.plan_kind))
        if r.plan_kind == "per_profile":
            label = i18n._("%(plan)s, %(n)s profiles", plan=label, n=r.quantity)
        person = lines(link(f"{base}/{'profiles' if base == '/admin' else 'clients'}/{r.profile_id}", r.profile.code), r.profile.full_name)
        cells = [dt(r.created_at), person] + ([r.partner.brand_name if r.partner else "VOW"] if show_seller else []) + [
            label, inr(r.amount_inr), r.reference or i18n._("Not given yet"), badge(r.status)]
        acts = [act("Mark paid", f"{base}/requests/{r.id}", "good", action="paid"),
                act("Cancel", f"{base}/requests/{r.id}", action="cancel")] if r.status == "new" else []
        rows.append(row(cells, acts))
    return rows


def decide_request(db, rid, action, user, partner_id=None):
    """Mark a plan request paid or cancelled. -> a message for the person who clicked, or None when it is not theirs."""
    r = db.get(PlanRequest, rid)
    if not r or r.status != "new" or (partner_id and r.partner_id != partner_id):
        return None
    if action == "paid":
        membership.mark_paid(db, r, user.id, link=f"{settings.public_url}/me/{r.profile.token}")
        return i18n._("Marked paid. The sale is recorded and %(code)s can carry on.", code=r.profile.code)
    r.status, r.decided_at = "cancelled", now()
    db.commit()
    return i18n._("Request cancelled.")


@router.get("/requests")
def plan_requests(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    vpa = rates.text(db, "upi_id")
    return page(request, user, "Plan requests",
                intro="Members who asked for a plan on their page. When the money has reached you, mark it paid: that records "
                      "the sale and switches the plan on. Requests from a partner's clients are the partner's to confirm.",
                notice="" if vpa else "Members cannot see where to pay yet. Add your UPI ID under Prices and limits.",
                links=[("Prices and limits", "/admin/rates"), ("VOW's plans", "/admin/plans")],
                tables=[table("", ["Asked", "Member", "Pays", "Plan", "Amount", "UPI reference", "Status"],
                              request_rows(db.query(PlanRequest), "/admin", show_seller=True), "Nobody has asked for a plan yet.")])


@router.post("/requests/{rid}")
async def plan_request_decide(rid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    msg = decide_request(db, rid, (await request.form()).get("action"), user)
    return back(request, "/requests", msg or "That request is already decided.", "ok" if msg else "bad")


# ---------------------------------------------------------------- money: VOW's own sales, and partner wallets
SALE_COLUMNS = ["When", "Profile", "Plan", "Amount", "How", "Note"]


def sale_rows(q):
    return [row([dt(p.created_at), p.profile.code if p.profile else "", choices.SALE_LABEL.get(p.plan_kind, p.plan_kind),
                 inr(p.amount_inr), lines(p.method, p.reference), p.note]) for p in q.order_by(Payment.id.desc()).limit(300)]


async def read_sale(request, db, partner_id):
    """-> kwargs for ledger.record_sale, or a message when the form is wrong."""
    f = await request.form()
    amount = as_int(f.get("amount_inr"), 1, 100_000_000)
    if f.get("plan_kind") not in choices.PLAN_LABEL or amount is None:
        return None, i18n._("Pick a plan and enter the amount collected.")
    profile = None
    code = (f.get("profile_code") or "").strip().upper()
    if code:
        profile = db.query(Profile).filter(Profile.code == code).first()
        if not profile or (partner_id and profile.partner_id != partner_id):
            return None, i18n._("No profile with that code among your clients.") if partner_id else i18n._("No profile with that code.")
    # two bureaus whose clients match settle the commission between themselves: a sale is never shared through VOW
    # (sales shared before December 2026 keep their record: Payment.co_partner_id, ledger.settle)
    return dict(partner_id=partner_id, profile_id=profile.id if profile else None, plan_kind=f.get("plan_kind"),
                amount_inr=amount, method=f.get("method") or "", reference=f.get("reference") or "", note=f.get("note") or ""), None


def start_from_sale(db, payment) -> str:
    """A sale recorded by hand against a member also starts what they paid for. -> a few words to add to the message."""
    p = payment.profile
    if not p or payment.plan_kind not in ("per_profile", *membership.PLAN_DAYS):
        return ""
    theirs = Plan.partner_id == payment.partner_id if payment.partner_id else Plan.partner_id.is_(None)
    plan = db.query(Plan).filter(Plan.kind == "per_profile", theirs).first()
    quantity = max(1, payment.amount_inr // plan.price_inr) if payment.plan_kind == "per_profile" and plan and plan.price_inr else 1
    membership.start(db, p, payment.plan_kind, quantity)
    if membership.plan_on(p):
        return i18n._("%(code)s now has no limit on profiles.", code=p.code)
    return i18n._("%(code)s now has %(left)s profiles left.", code=p.code, left=membership.allowance(db, p)["left"])


def split_rows(q, mine=False):
    """Partner sales with the split. `mine` is the partner's own view (no partner column, no buttons)."""
    rows = []
    for p in q.order_by(Payment.id.desc()).limit(300):
        pct = p.share_pct or 0
        co = p.co_share_inr or 0
        keeps = f"{inr(p.partner_share_inr)} ({100 - pct}%)" if not co else \
            lines(inr(p.partner_share_inr), i18n._("and %(amount)s to %(broker)s", amount=inr(co),
                                                broker=p.co_partner.brand_name if p.co_partner else i18n._("the other broker")))
        cells = [dt(p.created_at)] + ([] if mine else [p.partner.brand_name if p.partner else ""]) + [
            p.profile.code if p.profile else "", choices.SALE_LABEL.get(p.plan_kind, p.plan_kind), inr(p.amount_inr),
            keeps, f"{inr(p.platform_share_inr)} ({pct}%)", lines(p.method, p.reference), badge("settled" if p.settled else "due")]
        acts = [act("Mark received", f"/admin/payments/{p.id}/settle", "good")] if not mine and not p.settled else []
        rows.append(row(cells, acts))
    return rows


@router.get("/payments")
def payments(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    direct = db.query(Payment).filter(Payment.partner_id.is_(None))
    by_partners = db.query(Payment).filter(Payment.partner_id.isnot(None))
    tiles = [("Your direct sales", inr(total(db, Payment.amount_inr, Payment.partner_id.is_(None))), "#"),
             ("Your share of partner sales", inr(total(db, Payment.platform_share_inr, Payment.partner_id.isnot(None))), "#"),
             ("Still due from partners", inr(due(db)), "#"),
             ("Paid into wallets", inr(total(db, WalletEntry.amount_inr, WalletEntry.kind == "topup")), "/admin/wallets")]
    rec = form("Record a direct sale", "/admin/payments", [
        F("profile_code", "Profile code", placeholder="Optional"),
        F("plan_kind", "Plan", "select", options=choices.PLAN_KINDS, required=True),
        F("amount_inr", "Amount collected (₹)", "number", min=1, required=True),
        F("method", "How", "select", options=choices.PAY_METHODS), F("reference", "Reference", placeholder="UPI ref, receipt no."),
        F("note", "Note")], "Record sale", intro="For members who pay VOW directly. Partners record their own sales on their dashboard.")
    share = rates.get(db, "platform_share_pct")
    return page(request, user, "Payments", tiles=tiles, forms=[rec],
                intro=f"Partners collect from their clients and record each sale. {share}% of it is yours, fixed at the moment "
                      "the sale is recorded. Mark it received when the partner pays you.",
                links=[("Change prices and shares", "/admin/rates"), ("Partner wallets", "/admin/wallets")],
                tables=[table("Partner sales", ["When", "Partner", "Client", "Plan", "Collected", "Partner keeps", "Your share", "How", "Your share is"],
                              split_rows(by_partners), "No partner has recorded a sale yet."),
                        table("Direct sales", SALE_COLUMNS, sale_rows(direct), "No sales recorded yet.")])


@router.post("/payments/{pid}/settle")
def payment_settle(pid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    p = db.get(Payment, pid)
    if p and ledger.settle(db, p, user.id) and p.co_share_inr:
        return back(request, "/payments", f"Marked as received. {inr(p.co_share_inr)} went into {p.co_partner.brand_name}'s wallet.")
    return back(request, "/payments", "Marked as received.")


# ---------------------------------------------------------------- the numbers you set yourself (services/rates.py)
RATE_FIELDS = [
    ("platform_share_pct", "Your share of partner sales (%)", "Partners keep the rest. Applies to sales recorded from now on."),
    ("unlock_price_inr", "Price to open one VOW profile (₹)", "Charged to the partner's wallet, on top of the share. Nothing "
     "is charged when they open it for a client who is on their 6-month or 12-month plan."),
    ("free_scroll", "Free profiles for a new member", "In all: morning picks, scroll and map count together. A free profile "
     "shows details only, no photos. After this they pay for the next ones, take a plan or bring a friend."),
    ("pack_size", "Profiles in a pack", "How many a member buys at a time: \"the next 5\". Each one costs the seller's "
     "Per profile price (yours is under Plans), so 5 at ₹100 is ₹500. They come with photos."),
    ("scroll_per_referral", "More profiles per friend who joins", "Opened, with photos, when a friend joins through their link and "
     "adds a photo."),
    ("network_owner_share_pct", "A broker's share when their client is opened (%)", "Of the opening price, credited to the wallet "
     "of the broker whose client it is. You keep the rest. Profiles VOW onboarded: all of it is yours."),
    ("biodata_per_day", "Biodata files a partner may upload a day", "Each file becomes a profile for you to review."),
    ("ai_daily_inr", "AI spend a day (₹)", "The most the AI agents may use in a day at Anthropic's listed prices. When it is "
     "reached they fall back to plain rules until midnight. 0 switches the AI off. The Engines page shows what was used."),
]
UPI = re.compile(r"^[\w.\-]{2,}@[A-Za-z]\w+$")          # name@bank


@router.get("/rates")
def rates_page(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    fields = [F(key, label, "number", min=rates.LIMITS[key][0], max=rates.LIMITS[key][1], required=True, help=hint)
              for key, label, hint in RATE_FIELDS]
    values = {key: rates.get(db, key) for key, _, _ in RATE_FIELDS}
    share, price = values["platform_share_pct"], values["unlock_price_inr"]
    pay = form("Where members pay you", "/admin/rates/upi", [
        F("upi_id", "Your UPI ID", placeholder="yourname@bank", maxlength=80,
          help="Shown to a member who asks for one of VOW's plans, with a pay button and a code to scan."),
        F("upi_name", "Name on that UPI ID", placeholder="VOW", maxlength=60)], "Save",
        {"upi_id": rates.text(db, "upi_id"), "upi_name": rates.text(db, "upi_name")},
        intro="Members who join VOW directly pay you by UPI and you confirm it under Plan requests. A partner's clients "
              "pay the partner, at the UPI ID on the partner's own brand page.")
    reach = form("Where people message you", "/admin/rates/contact", [
        F("contact_whatsapp", "WhatsApp number for help", "tel", ui="phone",
          help="Shown to partners in their menu and on a profile that joined VOW directly, and to members who joined directly "
               "on their own page. Leave it empty and those pages show no number.")], "Save",
        {"contact_whatsapp": rates.text(db, "contact_whatsapp")},
        intro="A partner who needs you (their wallet, a paused page, an introduction to someone who joined VOW directly) taps "
              "this number. Use one that a person answers.")
    return page(request, user, "Prices and limits",
                intro=f"Right now: a partner keeps {100 - share}% of what they collect and you get {share}%. Opening a VOW "
                      f"profile costs them {inr(price)} on top. Change any number here; it takes effect at once.",
                forms=[form("", "/admin/rates", fields, "Save", values), pay, reach])


@router.post("/rates/contact")
async def rates_contact(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    raw = ((await request.form()).get("contact_whatsapp") or "").strip()
    number = whatsapp.normalise(raw)
    if raw and not number:
        return back(request, "/rates", "Enter a 10-digit Indian mobile number.", "bad")
    rates.put_text(db, "contact_whatsapp", number or "")
    return back(request, "/rates", "Saved. Partners and members now see this number." if number else "Saved. No number is shown.")


@router.post("/rates/upi")
async def rates_upi(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    f = await request.form()
    vpa = (f.get("upi_id") or "").strip()
    if vpa and not UPI.match(vpa):
        return back(request, "/rates", "That does not look like a UPI ID. It reads like name@bank.", "bad")
    rates.put_text(db, "upi_id", vpa)
    rates.put_text(db, "upi_name", f.get("upi_name") or "")
    return back(request, "/rates", "Saved. Members see this when they ask for a plan.")


@router.post("/rates")
async def rates_save(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    f = await request.form()
    new = {key: as_int(f.get(key), *rates.LIMITS[key]) for key, _, _ in RATE_FIELDS if key in f}
    if not new or any(v is None for v in new.values()):
        return back(request, "/rates", "Every box needs a whole number in its range (the share is 0 to 100).", "bad")
    for key, value in new.items():
        rates.put(db, key, value)
    return back(request, "/rates", "Saved. New sales and new profile opens use these numbers.")


@router.post("/payments")
async def payment_add(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    kw, err = await read_sale(request, db, None)
    if err:
        return back(request, "/payments", err, "bad")
    payment = ledger.record_sale(db, user_id=user.id, **kw)
    return back(request, "/payments", " ".join(x for x in (i18n._("Sale recorded."), start_from_sale(db, payment)) if x))


@router.get("/wallets")
def wallets(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    partners_ = db.query(Partner).order_by(Partner.brand_name).all()
    options = [(str(p.id), p.brand_name) for p in partners_]
    rows = [row([p.brand_name, inr(wallet.balance(db, p.id)), inr(p.credit_limit_inr or 0),
                 db.query(Unlock).filter(Unlock.partner_id == p.id).count(), badge(p.status)]) for p in partners_]
    entries = [row([dt(e.created_at), e.partner.brand_name, wallet.KINDS.get(e.kind, e.kind),
                    e.note, inr(e.amount_inr)]) for e in db.query(WalletEntry).order_by(WalletEntry.id.desc()).limit(200)]
    add = form("Record money with a partner", "/admin/wallets", [
        F("partner_id", "Partner", "select", options=options, required=True, long=True),
        F("kind", "What happened", "select", options=[("topup", "They paid you"), ("payout", "You paid out their earnings"),
                                                      ("adjust", "A correction")], required=True),
        F("amount_inr", "Amount (₹)", "number", min=-1000000, max=10000000, required=True,
          help="For a correction, use a minus sign to take money off."),
        F("note", "Reference or note", placeholder="UPI ref")], "Record", {"kind": "topup"},
        intro=f"A partner pays you, you record it here, and their wallet goes up. Each network profile they open takes "
              f"{inr(rates.get(db, 'unlock_price_inr'))} off. A wallet also fills when another broker opens their client, or "
              "shares a sale with them; pay that out whenever they ask and record the payout. Their own sales are "
              "separate: see Payments.")
    limit = form("Let a partner run a tab", "/admin/wallets/limit", [
        F("partner_id", "Partner", "select", options=options, required=True),
        F("credit_limit_inr", "May go below zero by (₹)", "number", min=0, max=1000000, required=True)], "Save limit",
        intro="Zero means prepaid only. A limit lets a trusted partner open profiles first and pay you later.")
    asked = [row([dt(t.created_at), t.partner.brand_name, inr(t.amount_inr), t.reference],
                 [act("Money received", f"/admin/wallets/topup/{t.id}", "good", ok="1"), act("Not received", f"/admin/wallets/topup/{t.id}")])
             for t in db.query(WalletTopup).filter(WalletTopup.status == "new").order_by(WalletTopup.id)]
    return page(request, user, "Partner wallets", forms=[add, limit],
                top_tables=[table("Top-ups to confirm", ["When", "Partner", "They say they paid", "UPI reference"], asked)] if asked else [],
                tables=[table("Balances", ["Partner", "Balance", "May go below zero by", "Profiles opened", "Status"], rows, "No partners yet."),
                        table("Activity", ["When", "Partner", "What", "Note", "Amount"], entries, "Nothing yet.")])


@router.post("/wallets")
async def wallet_add(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    f = await request.form()
    partner, amount = db.get(Partner, as_int(f.get("partner_id")) or 0), as_int(f.get("amount_inr"))
    if not partner or not amount:
        return back(request, "/wallets", "Pick a partner and enter an amount.", "bad")
    kind = f.get("kind") if f.get("kind") in ("topup", "payout", "adjust") else ("topup" if amount > 0 else "adjust")
    if kind == "topup" and amount < 0:
        kind = "adjust"
    if kind == "payout":
        amount = -abs(amount)
        if wallet.balance(db, partner.id) + amount < 0:
            return back(request, "/wallets", f"{partner.brand_name}'s wallet only holds {inr(wallet.balance(db, partner.id))}.", "bad")
    wallet.add_entry(db, partner.id, kind, amount, f.get("note") or "", user.id)
    return back(request, "/wallets", f"{partner.brand_name}'s wallet is now {inr(wallet.balance(db, partner.id))}.")


@router.post("/wallets/topup/{tid}")
async def wallet_topup_decide(request: Request, tid: int, db=Depends(get_db), user=Depends(admin_required)):
    """A partner said they paid. Check your bank or UPI app for the reference, then confirm or drop it."""
    t = db.get(WalletTopup, tid)
    if not t or t.status != "new":
        return back(request, "/wallets", "That top-up was already decided.", "bad")
    ok = bool((await request.form()).get("ok"))
    t.status, t.decided_at = ("confirmed" if ok else "dropped"), now()
    db.commit()
    if not ok:
        return back(request, "/wallets", f"Dropped. {t.partner.brand_name}'s wallet is unchanged.")
    wallet.add_entry(db, t.partner_id, "topup", t.amount_inr, f"UPI ref {t.reference}", user.id)
    return back(request, "/wallets", f"{t.partner.brand_name}'s wallet is now {inr(wallet.balance(db, t.partner_id))}.")


@router.post("/wallets/limit")
async def wallet_limit(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    f = await request.form()
    partner, limit = db.get(Partner, as_int(f.get("partner_id")) or 0), as_int(f.get("credit_limit_inr"), 0)
    if not partner or limit is None:
        return back(request, "/wallets", "Pick a partner and enter a limit.", "bad")
    partner.credit_limit_inr = limit
    db.commit()
    return back(request, "/wallets", "Limit saved.")


# ---------------------------------------------------------------- engines (app/jobs.py)
REACTIONS = [
    ("Two people both say interested", "Creates the introduction, messages both, alerts you."),
    ("Someone says interested in a member", "That person moves to the front of the member's next picks."),
    ("A member replies on WhatsApp in plain words", "\"Pause\", \"still looking\" or \"we got engaged\" updates the profile. "
     "Anything else comes to you. STOP ends all messages."),
    ("Three WhatsApp messages in a row fail", "Stops messaging that number and hides the profile from picks until they fix it."),
    ("A member goes quiet for two weeks", "They drop down everyone's picks. At 45 days the freshness sweep pauses them."),
    ("A friend joins through a member's link and adds a photo", "Opens more profiles for that member, and tells them on "
     "WhatsApp and on their page."),
    ("A member uses up their free profiles", "The picks stop. Their page shows two doors: a plan, or invite a friend."),
    ("A member asks for a plan", "They see where to pay. You, or their partner, get the request; marking it paid records "
     "the sale with its split and switches the plan on."),
    ("A member reports a profile", "The two are never shown to each other again, and the report waits for you under Reports."),
    ("A member asks to be deleted", "Their profile is hidden that second. You erase it for good from their profile page."),
    ("A member asks for their link again", "It is sent to the WhatsApp number on their profile. Until WhatsApp sending is "
     "on, it shows on your overview instead, with a button to send it yourself."),
    ("Someone asks for a wedding service", "You are alerted. Send a price from Service requests; a member sees it on "
     "their page with a pay button. Marking it paid records the payment and shows it as booked."),
    ("A member answers the question of the day", "Shared answers lift a match and show on the card as \"you both said\"."),
    ("A member draws regions on the map", "Picks and the scroll only show people inside those circles."),
    ("A partner records a sale", "Your share is fixed at that moment and shows as due until you mark it received."),
    ("Two people both say interested, and a matchmaker looks after one of them", "The match shows under Introductions for "
     "that matchmaker, with the other matchmaker's WhatsApp, or yours when the other person joined VOW directly."),
    ("A partner opens a profile from the network", "Their wallet is charged the price you set; no balance, no open. If it "
     "is another broker's client, that broker's wallet gets its share the same second, and the partner who opened it sees "
     "that broker's WhatsApp."),
    ("A partner asks for an introduction to another broker's client", "The request goes to that broker, who asks their "
     "client and answers. Each broker sees the other's WhatsApp from the start."),
    ("A matchmaker shows a person to one of their clients", "The person is on the client's own page at once, with photos "
     "unless that person's own matchmaker holds them back. It does not use up the profiles the client may see for themselves."),
    ("A matchmaker chooses who sees a client", "With photos, without photos, or not on the app. From the next page anyone "
     "opens, no photo is sent to another page (a photo link already given out stops working within twelve hours), and a client "
     "taken off the app leaves picks, Browse, the map and the city pages. Other matchmakers still see the details."),
    ("A matchmaker opens a profile for a client on their 6-month or 12-month plan", "Nothing is taken from the wallet: you "
     "have your share of that plan already."),
    ("A member has seen their free profiles", "Their page offers the next ones for a price (with photos), a plan, or a "
     "friend's joining. Free profiles show details only."),
]

@router.get("/engines")
def engines(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    from .. import jobs
    rows = []
    for key, name, at, what, _ in jobs.JOBS:
        last = db.query(JobRun).filter(JobRun.job == key).order_by(JobRun.id.desc()).first()
        rows.append(row([name, what, at.strftime("%H:%M") + " IST, daily",
                         lines(dt(last.started_at), last.result) if last else "Never",
                         badge("ok", "good") if last and last.ok else badge("failed", "bad") if last else ""],
                        [act("Run now", f"/admin/engines/{key}")]))
    from agents import llm
    day, limit = track.today(), rates.get(db, "ai_daily_inr")
    since = day - timedelta(days=29)
    cost = lambda *where: float(total(db, AiCall.cost_inr, *where) or 0)   # noqa: E731
    ai = []
    for key, (what, cap) in llm.JOBS.items():
        q = db.query(AiCall).filter(AiCall.job == key, AiCall.day >= since)
        if not q.count() and key == "other":
            continue
        ai.append(row([key.capitalize(), what, f"{q.filter(AiCall.day == day).count()} of {cap}", q.count(),
                       f"{int(total(db, AiCall.tokens_in + AiCall.tokens_out, AiCall.job == key, AiCall.day >= since)):,}",
                       f"₹{cost(AiCall.job == key, AiCall.day >= since):,.2f}", q.filter(AiCall.ok.is_(False)).count() or ""]))
    failed = [row([dt(e.created_at), f"{e.method} {e.path}", f"{e.kind}: {e.detail}"[:200]])
              for e in db.query(ErrorLog).filter(ErrorLog.created_at >= now() - timedelta(days=14)).order_by(ErrorLog.id.desc()).limit(30)]
    ai_state = "Off: no key" if not settings.anthropic_api_key else "Off: limit is 0" if limit <= 0 else "On"
    tiles = [("Scheduler", "On" if settings.jobs_enabled else "Off", "#"), ("WhatsApp sending", "On" if whatsapp.configured() else "Off", "/admin/whatsapp"),
             ("AI (Claude)", ai_state, "/admin/rates"),
             ("AI used today", f"₹{cost(AiCall.day == day):,.2f} of ₹{limit:,}", "/admin/rates"),
             ("AI used this month", f"₹{cost(AiCall.day >= day.replace(day=1)):,.2f}", "#"),
             ("Pages that failed, 14 days", len(failed), "#")]
    return page(request, user, "Engines", tiles=tiles,
                intro="What runs without you. The first table runs on a clock. The second reacts the moment something "
                      "happens, and each reaction feeds the next: a dead number hides a profile, a reply brings it back, "
                      "a friend joining opens more of the scroll. The AI can never spend more in a day than the limit "
                      "you set under Prices and limits; past it, every agent falls back to plain rules.",
                tables=[table("On a clock", ["Engine", "What it does", "When", "Last run", "State"], rows),
                        table("The moment something happens", ["When this happens", "The product does this"],
                              [row(list(r)) for r in REACTIONS]),
                        table("What the AI does, and what it used in the last 30 days",
                              ["Agent", "What it does", "Calls today, of its limit", "Calls", "Tokens", "Cost", "Failed"], ai),
                        table("Pages that failed", ["When", "Page", "What went wrong"], failed,
                              empty="No page has failed in the last 14 days.")])


@router.post("/engines/{key}")
def engine_run(key: str, request: Request, user=Depends(admin_required)):
    from .. import jobs
    if key not in jobs.BY_KEY:
        raise HTTPException(404)
    run = jobs.run_job(key, manual=True)
    return back(request, "/engines", f"{jobs.BY_KEY[key][1]}: {run.result}", "ok" if run.ok else "bad")


# ---------------------------------------------------------------- matches (agents/matchmaker.py)
@router.get("/matches")
def matches(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    rows = [row([lines(who(m.a), "and"), who(m.b), m.score, m.note, badge(m.status)],
                [act(s.capitalize(), f"/admin/matches/{m.id}", status=s) for s in ("sent", "accepted", "declined") if s != m.status])
            for m in db.query(Match).order_by(Match.status.desc(), Match.score.desc()).limit(300)]
    run = form("", "/admin/matches/run", [F("top", "Suggestions per person", "number", min=1, max=10)], "Suggest matches",
               {"top": 3}, "Runs the matchmaker over active profiles. It proposes pairs with its reasons; you decide what to send.")
    return page(request, user, "Suggested matches", forms=[run],
                tables=[table("Suggested pairs", ["Person", "Match", "Score", "Why", "Status"], rows, "No suggestions yet.")])


@router.post("/matches/run")
async def matches_run(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    from agents import matchmaker
    top = as_int((await request.form()).get("top"), 1, 10) or 3
    made = matchmaker.run(db, top=top)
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


# ---------------------------------------------------------------- growth: the funnel, experiments, and the agent
@router.get("/growth")
def growth(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    funnel = [row([label, today, week, before, month]) for label, today, week, before, month in track.funnel(db)]
    exps = []
    for e in db.query(Experiment).order_by(Experiment.id.desc()).limit(200):
        acts = [act("Start", f"/admin/growth/{e.id}", "good", status="running")] if e.status == "proposed" else []
        if e.status in ("proposed", "running"):
            acts.append(act("Drop", f"/admin/growth/{e.id}", status="dropped"))
        exps.append(row([dt(e.created_at), lines(e.name, "From the growth agent" if e.source == "agent" else ""), e.hypothesis,
                         e.metric, e.result, badge(e.status, {"running": "warn", "won": "good", "lost": "bad"}.get(e.status))], acts))
    add = form("Log an experiment", "/admin/growth", [
        F("name", "Name", required=True, maxlength=120), F("metric", "The one number it should move", maxlength=80,
                                                          placeholder="Joined through a friend's link"),
        F("hypothesis", "If we ..., then ... because ...", "textarea", maxlength=1500)], "Add as proposed")
    open_ = [(str(e.id), e.name) for e in db.query(Experiment).filter(Experiment.status == "running")]
    close = form("Close a running experiment", "/admin/growth/close", [
        F("id", "Experiment", "select", options=open_, required=True),
        F("status", "It", "select", options=[("won", "Won"), ("lost", "Lost")], required=True),
        F("result", "What happened, with the number", "textarea", maxlength=1500, required=True)], "Save result",
        intro="Write what actually happened. The growth agent reads every result before it proposes the next idea, "
              "so a lost experiment is never tried again.")
    ask = form("", "/admin/growth/ask", [], "Ask Claude for a second idea" if settings.anthropic_api_key else "Suggest the next experiment",
               intro="Each week a script finds the step of the funnel that leaks most and proposes the next untried idea for it. "
               + ("This button asks Claude instead: it also reads every experiment below and the Growth notes in Memory."
                  if settings.anthropic_api_key else "This button does the same now. With an AI key set, it asks Claude for a second idea."))
    return page(request, user, "Growth",
                intro="Every step a person takes is counted here, with no personal detail. One experiment runs at a time.",
                top_tables=[table("Funnel", ["Step", "Today", "Last 7 days", "7 days before", "Last 30 days"], funnel),
                            table("Experiments", ["Logged", "Name", "Hypothesis", "Metric", "Result", "State"], exps,
                                  "No experiments yet. Log the first one, or ask the agent.")],
                forms=([close] if open_ else []) + [add, ask])


@router.post("/growth")
async def growth_add(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    f = await request.form()
    name = (f.get("name") or "").strip()
    if len(name) < 3:
        return back(request, "/growth", "Give the experiment a name.", "bad")
    db.add(Experiment(name=name[:120], hypothesis=(f.get("hypothesis") or "").strip()[:1500],
                      metric=(f.get("metric") or "").strip()[:80], source="you"))
    db.commit()
    return back(request, "/growth", "Logged.")


@router.post("/growth/ask")
def growth_ask(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    from agents import growth as agent
    try:
        result = agent.run(db, force=True, use_llm=True)
    except Exception as exc:  # Claude is an outside service; show the reason instead of a crash page
        return back(request, "/growth", f"Could not get an idea from Claude: {type(exc).__name__}", "bad")
    return back(request, "/growth", f"Growth: {result}", "bad" if result.startswith("skipped") else "ok")


@router.post("/growth/close")
async def growth_close(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    f = await request.form()
    e, result = db.get(Experiment, as_int(f.get("id")) or 0), (f.get("result") or "").strip()
    if not e or f.get("status") not in ("won", "lost") or not result:
        return back(request, "/growth", "Pick the experiment, say whether it won, and write what happened.", "bad")
    e.status, e.result = f.get("status"), result[:1500]
    db.add(Note(dept="growth", kind="lesson" if e.status == "won" else "mistake",
                text=f"Experiment \"{e.name}\" {e.status}: {result[:400]}"))      # so every agent remembers it
    db.commit()
    return back(request, "/growth", "Result saved, and filed under Growth in Memory.")


@router.post("/growth/{eid}")
async def growth_update(eid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    e, status = db.get(Experiment, eid), (await request.form()).get("status")
    if e and status in ("running", "dropped"):
        if status == "running" and db.query(Experiment).filter(Experiment.status == "running", Experiment.id != eid).count():
            return back(request, "/growth", "One experiment at a time. Close the running one first.", "bad")
        e.status = status
        db.commit()
    return back(request, "/growth", "Saved.")


# ---------------------------------------------------------------- shared memory (app/memory.py)
@router.get("/memory")
def memory_page(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    tables = []
    for key, label in memory.DEPARTMENTS:
        rows = [row([badge(n.kind, {"rule": "good", "mistake": "bad", "lesson": "warn"}.get(n.kind)), n.text, dt(n.created_at)],
                    [act("Remove", f"/admin/memory/{n.id}/delete")])
                for n in db.query(Note).filter(Note.dept == key).order_by(Note.id)]
        tables.append(table(label, ["Kind", "Note", "Added"], rows, "No notes yet."))
    add = form("Add a note", "/admin/memory", [
        F("dept", "Department", "select", options=memory.DEPARTMENTS, required=True),
        F("kind", "Kind", "select", options=[(k, k.capitalize()) for k in memory.KINDS], required=True),
        F("text", "The note", "textarea", maxlength=600, required=True,
          placeholder="One rule, lesson or mistake. Write the recipe, not the story.")], "Add note")
    return page(request, user, "Memory",
                intro="What the product has learnt, filed by department. Each agent reads its own department before it acts: "
                      "the growth agent reads Growth, the reply engine reads Operations. Label a mistake as a mistake so "
                      "it is not repeated as if it had worked.",
                forms=[add], tables=tables)


@router.post("/memory")
async def memory_add(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    f = await request.form()
    text = (f.get("text") or "").strip()
    if f.get("dept") not in dict(memory.DEPARTMENTS) or f.get("kind") not in memory.KINDS or len(text) < 5:
        return back(request, "/memory", "Pick a department and a kind, and write the note.", "bad")
    db.add(Note(dept=f.get("dept"), kind=f.get("kind"), text=text[:600]))
    db.commit()
    return back(request, "/memory", "Noted.")


@router.post("/memory/{nid}/delete")
def memory_delete(nid: int, request: Request, db=Depends(get_db), user=Depends(admin_required)):
    n = db.get(Note, nid)
    if n:
        db.delete(n)
        db.commit()
    return back(request, "/memory", "Removed.")
