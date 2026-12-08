"""The day's numbers, for the owner: a page in the dashboard, and feeds a Google Sheet can read (app/summary.py).

  /admin/summary              one India day: who joined, who matched whom, money, and what is waiting
  /feeds/<key>/<name>.csv     the same facts as CSV, for =IMPORTDATA(...) in Google Sheets

Google fetches a feed from its own servers, with no login, so the address carries a long random key instead.
The key is made by the app, kept in the database and shown only on the summary page. Making a new one stops
every old address working.
"""
import hmac
import time
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from .. import choices, summary, throttle, track
from ..config import settings
from ..dash import row, table
from ..db import get_db
from ..security import admin_required
from ..ui import badge, dt, flash, inr, lines, link, render

router = APIRouter(include_in_schema=False)
KEPT: dict[str, tuple] = {}          # feed name -> (when it was built, the text): a sheet refreshing often costs nothing
KEEP_SECONDS = 300


def person(p):
    return lines(link(f"/admin/profiles/{p.id}", p.code), summary.brief(p)) if p else ""


@router.get("/admin/summary")
def summary_page(request: Request, day: str = "", db=Depends(get_db), user=Depends(admin_required)):
    try:
        when = date.fromisoformat(day) if day else track.today()
    except ValueError:
        when = track.today()
    when = min(when, track.today())
    s = summary.day(db, when)
    n = s["n"]
    tiles = [("New profiles", n["new"], "#"), ("Matched: both said yes", n["matched"], "#"), ("Said interested", n["interested"], "#"),
             ("Picks sent", n["picks"], "#"), ("Through partners", n["via_partners"], "#"), ("Through a friend's link", n["invited"], "#"),
             ("Plan requests", n["plan_requests"], "#"), ("Collected", inr(n["collected"]), "#"), ("Service requests", n["services"], "#")]
    tables = [
        table("Matched: both said yes", ["When", "First to say yes", "Then", "Introduction"],
              [row([dt(at), person(a), person(b), badge(state, "good" if state == "Introduced" else "warn" if state == "To introduce" else "muted")])
               for at, a, b, state in s["matched"]], empty="No pair said yes to each other on this day."),
        table("New profiles", ["Profile", "Brought in by", "How", "Status"],
              [row([person(p), p.partner.brand_name if p.partner else "VOW", summary.how(p), badge(p.status)]) for p in s["joined"]],
              empty="Nobody joined on this day."),
        table("Suggested by the matchmaker", ["Pair", "And", "Score", "Why", "Status"],
              [row([person(m.a), person(m.b), m.score, (m.note or "")[:200], badge(m.status)]) for m in s["suggested"]],
              empty="The matchmaker suggested nobody on this day."),
        table("Money recorded", ["Profile", "For", "Amount", "Sold by", "VOW's part"],
              [row([person(p.profile), choices.SALE_LABEL.get(p.plan_kind, p.plan_kind), inr(p.amount_inr),
                    p.partner.brand_name if p.partner else "VOW", inr(p.platform_share_inr)]) for p in s["paid"]],
              empty="No payment was recorded on this day.")]
    key = summary.feed_key(db)
    feeds = [(name, about, f'=IMPORTDATA("{settings.public_url}/feeds/{key}/{name}.csv")') for name, about in summary.FEEDS.items()]
    return render(request, "summary.html", user=user, title="Daily summary", s=s, tiles=tiles, tables=tables, feeds=feeds,
                  before=(when - timedelta(days=1)).isoformat(), after=(when + timedelta(days=1)).isoformat() if when < track.today() else "",
                  today=when == track.today(), digest=summary.digest(db, when))


@router.post("/admin/summary/key")
def new_key(request: Request, db=Depends(get_db), user=Depends(admin_required)):
    summary.feed_key(db, renew=True)
    KEPT.clear()
    flash(request, "New key made. The old addresses have stopped working: paste the new formulas into your sheet.")
    return RedirectResponse("/admin/summary#sheets", status_code=303)


@router.get("/feeds/{key}/{name}.csv")
def feed(key: str, name: str, request: Request, db=Depends(get_db)):
    if not throttle.allow("feed:" + throttle.who(request), 120, 3600):
        raise HTTPException(429, "Too many requests.")
    if name not in summary.FEEDS or not hmac.compare_digest(key.encode(), summary.feed_key(db).encode()):
        raise HTTPException(404)
    built, text = KEPT.get(name, (0, ""))
    if time.time() - built > KEEP_SECONDS:
        text = summary.feed(db, name)
        KEPT[name] = (time.time(), text)
    return Response(text, media_type="text/csv; charset=utf-8", headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})
