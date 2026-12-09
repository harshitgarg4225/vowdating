"""One day in VOW: who joined, who matched whom, what came in, and what is waiting for a person.

day(db, date) builds it for any India-time day. The dashboard page (Daily summary), the morning digest line and
the CSV feeds for Google Sheets all read from here, so they cannot disagree. Lists carry codes, never names or
numbers, so a sheet or a log can be shared without exposing anyone.
"""
import csv
import io
import secrets
from datetime import date, datetime, time, timedelta

from sqlalchemy import func

from . import choices, track
from .models import (Biodata, ErrorLog, IncomeDocument, IntroRequest, Match, Payment, Pick, PlanRequest, Profile, Report, Setting,
                     VasEnquiry, WalletTopup)

IST_AHEAD = timedelta(hours=5, minutes=30)      # times are stored in UTC; a "day" here is an India day
FEEDS = {"daily": "One row a day for the last 90 days: new profiles, matches, requests and money.",
         "profiles": "One row per profile: code, when they joined, who they are in broad strokes, and where they stand.",
         "matches": "One row per pair who both said interested: the two codes, when, and whether they are introduced.",
         "payments": "One row per payment: what it was for, the amount, who sold it and VOW's share."}


def bounds(day: date) -> tuple:
    """-> (start, end) of an India day, as the UTC times stored in the database."""
    start = datetime.combine(day, time(0, 0)) - IST_AHEAD
    return start, start + timedelta(days=1)


def india_day(stamp) -> date:
    return (stamp + IST_AHEAD).date()


def brief(p) -> str:
    """A person in a few words, with nothing that identifies them."""
    if not p or p.status == "deleted":
        return "Deleted member"
    return ", ".join(str(x) for x in (p.gender, p.age, (p.current_city or "").split(",")[0]) if x not in (None, ""))


def how(p) -> str:
    """How a profile came in."""
    if p.source == "partner":
        return "Added by their partner"
    return "A friend's link" if p.referred_by else "Joined on the site"


def mutual(db, start, end) -> list:
    """Pairs who both said interested, counted at the second yes. -> [(when, the first to say yes, the second, intro status)]"""
    out = []
    for pk in db.query(Pick).filter(Pick.action == "interested", Pick.acted_at >= start, Pick.acted_at < end).order_by(Pick.acted_at):
        other = db.query(Pick).filter(Pick.viewer_id == pk.candidate_id, Pick.candidate_id == pk.viewer_id,
                                      Pick.action == "interested").first()
        if not other or not other.acted_at or (other.acted_at, other.id) > (pk.acted_at, pk.id):
            continue                                              # no yes back yet, or this was the first of the two
        a, b = other.viewer, pk.viewer
        intro = db.query(IntroRequest).filter(IntroRequest.profile_id.in_((a.id, b.id)),
                                              IntroRequest.requester_code.in_((a.code, b.code))).first()
        out.append((pk.acted_at, a, b, {"connected": "Introduced", "declined": "Declined"}.get(intro.status if intro else "", "To introduce")))
    return out


def money(db, start, end) -> tuple:
    """-> (everything collected, VOW's own part of it) for payments recorded in this window."""
    q = db.query(func.coalesce(func.sum(Payment.amount_inr), 0), func.coalesce(func.sum(Payment.platform_share_inr), 0))
    collected, vow = q.filter(Payment.created_at >= start, Payment.created_at < end).one()
    return int(collected), int(vow)


def counts(db, start, end) -> dict:
    """The day as numbers."""
    real = db.query(Profile).filter(Profile.is_demo.is_(False), Profile.created_at >= start, Profile.created_at < end)
    collected, vow = money(db, start, end)
    acted = db.query(Pick).filter(Pick.acted_at >= start, Pick.acted_at < end)
    return dict(new=real.count(), via_partners=real.filter(Profile.partner_id.isnot(None)).count(),
                invited=real.filter(Profile.referred_by != "", Profile.referred_by.isnot(None)).count(),
                matched=len(mutual(db, start, end)), interested=acted.filter(Pick.action == "interested").count(),
                picks=db.query(Pick).filter(Pick.day == india_day(start)).count(),
                plan_requests=db.query(PlanRequest).filter(PlanRequest.created_at >= start, PlanRequest.created_at < end).count(),
                collected=collected, vow=vow,
                services=db.query(VasEnquiry).filter(VasEnquiry.created_at >= start, VasEnquiry.created_at < end).count(),
                biodatas=db.query(Biodata).filter(Biodata.created_at >= start, Biodata.created_at < end).count(),
                reports=db.query(Report).filter(Report.created_at >= start, Report.created_at < end).count(),
                errors=db.query(ErrorLog).filter(ErrorLog.created_at >= start, ErrorLog.created_at < end).count())


def waiting(db) -> list:
    """What needs a person right now. -> [(how many, what, where in the dashboard)], only the ones that are not zero."""
    real = db.query(Profile).filter(Profile.is_demo.is_(False))
    todo = [(real.filter(Profile.status == "new").count(), "profile to review and switch on", "profiles to review and switch on",
             "/admin/profiles"),
            (db.query(IncomeDocument).filter(IncomeDocument.status == "pending").count(), "income proof to check", "income proofs to check",
             "/admin/income"),
            (db.query(IntroRequest).filter(IntroRequest.status.in_(("new", "approved")), IntroRequest.partner_id.is_(None)).count(),
             "introduction to make", "introductions to make", "/admin/intros"),
            (db.query(PlanRequest).filter(PlanRequest.status == "new", PlanRequest.partner_id.is_(None)).count(),
             "plan request to confirm", "plan requests to confirm", "/admin/requests"),
            (db.query(VasEnquiry).filter(VasEnquiry.status.in_(("new", "contacted"))).count(), "service request to price",
             "service requests to price", "/admin/enquiries"),
            (db.query(Match).filter(Match.status == "proposed").count(), "matchmaker suggestion to look at",
             "matchmaker suggestions to look at", "/admin/matches"),
            (db.query(Report).filter(Report.status == "new").count(), "report to look at", "reports to look at", "/admin/reports"),
            (db.query(WalletTopup).filter(WalletTopup.status == "new").count(), "partner top-up to confirm", "partner top-ups to confirm",
             "/admin/wallets"),
            (real.filter(Profile.link_asked_at.isnot(None)).count(), "member asking for their link", "members asking for their link",
             "/admin/profiles?asked=1"),
            (real.filter(Profile.delete_asked_at.isnot(None), Profile.status != "deleted").count(), "member asking to be deleted",
             "members asking to be deleted", "/admin/profiles?leaving=1")]
    return [(count, one if count == 1 else many, href) for count, one, many, href in todo if count]


def day(db, when: date) -> dict:
    """Everything the summary page shows for one India day."""
    start, end = bounds(when)
    joined = db.query(Profile).filter(Profile.is_demo.is_(False), Profile.created_at >= start, Profile.created_at < end).order_by(Profile.id).all()
    suggested = db.query(Match).filter(Match.created_at >= start, Match.created_at < end).order_by(Match.score.desc()).all()
    paid = db.query(Payment).filter(Payment.created_at >= start, Payment.created_at < end).order_by(Payment.id).all()
    return dict(day=when, n=counts(db, start, end), joined=joined, matched=mutual(db, start, end), suggested=suggested, paid=paid,
                waiting=waiting(db) if when == track.today() else [])


def digest(db, when: date) -> str:
    """The day in one line, for the morning message and the log. Codes only."""
    n = counts(db, *bounds(when))
    pairs = [f"{a.code}+{b.code}" for _, a, b, _ in mutual(db, *bounds(when))]
    some = lambda count, one, many: f"{count} {one if count == 1 else many}"   # noqa: E731
    parts = [some(n["new"], "new profile", "new profiles") + (f" ({n['via_partners']} through partners)" if n["via_partners"] else ""),
             some(n["matched"], "pair matched", "pairs matched")
             + (": " + ", ".join(pairs[:12]) + (" and more" if len(pairs) > 12 else "") if pairs else ""),
             f"{n['interested']} said interested", some(n["plan_requests"], "plan request", "plan requests"),
             f"Rs {n['collected']:,} collected", some(n["services"], "service request", "service requests")]
    if n["errors"]:
        parts.append(some(n["errors"], "page error", "page errors"))
    todo = "; ".join(f"{count} {what}" for count, what, _ in waiting(db))
    return f"{when:%d %b %Y}: " + ", ".join(parts) + ". " + ("Waiting for you: " + todo + "." if todo else "Nothing is waiting for you.")


# ---------------------------------------------------------------- feeds a Google Sheet reads with IMPORTDATA
def feed_key(db, renew: bool = False) -> str:
    """The secret part of the feed addresses. Made on first use, kept in the database, never in the code."""
    row = db.get(Setting, "feed_key")
    if row and row.value and not renew:
        return row.value
    value = secrets.token_urlsafe(24)
    if row:
        row.value = value
    else:
        db.add(Setting(key="feed_key", value=value))
    db.commit()
    return value


def _csv(header, rows) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(header)
    w.writerows(rows)
    return out.getvalue()


def safe(text) -> str:
    """A cell that a spreadsheet will never run as a formula."""
    text = str(text if text is not None else "")
    return "'" + text if text[:1] in "=+-@" else text


def feed(db, name: str) -> str:
    """One CSV feed by name. Codes, never names or numbers."""
    if name == "daily":
        rows = []
        for back in range(90):
            when = track.today() - timedelta(days=back)
            n = counts(db, *bounds(when))
            rows.append([when.isoformat(), n["new"], n["via_partners"], n["invited"], n["matched"], n["interested"], n["picks"],
                         n["plan_requests"], n["collected"], n["vow"], n["services"], n["biodatas"], n["reports"]])
        return _csv(["Day", "New profiles", "Through partners", "Through a friend's link", "Matched pairs", "Said interested", "Picks sent",
                     "Plan requests", "Collected (Rs)", "VOW's part (Rs)", "Service requests", "Biodatas uploaded", "Reports"], rows)
    if name == "profiles":
        people = db.query(Profile).filter(Profile.is_demo.is_(False), Profile.status != "deleted").order_by(Profile.id.desc()).limit(5000)
        return _csv(["Code", "Joined", "Gender", "Age", "City", "Brought in by", "How", "Status", "Income", "Photos", "Plan", "Invited by",
                     "Last opened"],
                    [[p.code, india_day(p.created_at).isoformat() if p.created_at else "", p.gender, p.age or "", safe(p.current_city),
                      safe(p.partner.brand_name) if p.partner else "VOW", how(p), p.status, p.income_status, len(p.photos),
                      choices.PLAN_LABEL.get(p.plan_kind, "") if p.plan_until and p.plan_until >= track.today() else "", p.referred_by or "",
                      india_day(p.last_seen_at).isoformat() if p.last_seen_at else ""] for p in people])
    if name == "matches":
        start, end = bounds(track.today() - timedelta(days=365))[0], bounds(track.today())[1]
        return _csv(["When", "Code A", "A", "Code B", "B", "Introduction"],
                    [[india_day(at).isoformat(), a.code, safe(brief(a)), b.code, safe(brief(b)), state] for at, a, b, state in mutual(db, start, end)][::-1])
    if name == "payments":
        rows = db.query(Payment).order_by(Payment.id.desc()).limit(5000)
        return _csv(["When", "Profile code", "For", "Amount (Rs)", "Sold by", "VOW's part (Rs)", "How", "Received by VOW"],
                    [[india_day(p.created_at).isoformat(), p.profile.code if p.profile else "", choices.SALE_LABEL.get(p.plan_kind, p.plan_kind),
                      p.amount_inr, safe(p.partner.brand_name) if p.partner else "VOW", p.platform_share_inr, p.method or "",
                      "Yes" if p.settled else "Not yet"] for p in rows])
    raise KeyError(name)
