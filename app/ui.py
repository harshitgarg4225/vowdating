"""Template helpers shared by every page."""
import os
import time
from datetime import datetime, timedelta

from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape

from . import choices
from .config import settings
from .tenancy import PAGE
from .text import discreet

templates = Jinja2Templates(directory=os.path.join(os.path.dirname(__file__), "templates"))

TONES = {"active": "good", "verified": "good", "approved": "good", "connected": "good", "sent": "good",
         "accepted": "good", "settled": "good", "new": "warn", "pending": "warn", "proposed": "warn",
         "contacted": "warn", "due": "warn", "rejected": "bad", "declined": "bad", "suspended": "bad",
         "paused": "muted", "unverified": "muted", "closed": "muted", "demo": "muted"}


def inr(n):
    """1234567 -> ₹12,34,567 (Indian grouping)."""
    if n is None:
        return "Not set"
    s = str(abs(int(n)))
    if len(s) > 3:
        head, tail, parts = s[:-3], s[-3:], []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + parts + [tail])
    return ("-" if n < 0 else "") + "₹" + s


def dt(v):
    """A date for people in India. Times are stored in UTC, so a late-evening event is shown on the right day."""
    if isinstance(v, datetime):
        v = v + timedelta(hours=5, minutes=30)
    return v.strftime("%d %b %Y") if v else ""


def badge(text, tone=None):
    text = str(text or "")
    tone = tone or ("bad" if text.startswith("failed") else "muted" if text.startswith("skipped") else TONES.get(text, ""))
    return Markup('<span class="badge %s">%s</span>') % (tone, text)


def link(href, text):
    return Markup('<a href="%s">%s</a>') % (href, text)


def lines(*parts):
    """Stack short lines in one table cell."""
    return Markup("<br>").join(escape(p) for p in parts if p not in (None, ""))


templates.env.filters.update(inr=inr, dt=dt, discreet=discreet)
def _globals():
    from . import geo, why
    from .onboarding import public_facts
    from .services.photos import photo_url
    return dict(choices=choices, settings=settings, asset_v=str(int(time.time())), badge=badge, photo_url=photo_url,
                public_facts=public_facts, page_colour=PAGE, why_lines=why.lines, cities_url="/api/cities.json?n=" + str(len(geo.SPOT)))


templates.env.globals.update(_globals())


def flash(request, msg, kind="ok"):
    request.session["flash"] = request.session.get("flash", []) + [[kind, msg]]


def render(request, name, status_code=200, **ctx):
    ctx["flashes"] = request.session.pop("flash", [])
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)
