"""Template helpers shared by every page."""
import os
import time
from datetime import datetime, timedelta

from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape

from . import choices, i18n
from .config import settings
from .tenancy import PAGE
from .text import discreet

templates = Jinja2Templates(directory=os.path.join(os.path.dirname(__file__), "templates"))
# every sentence in a template goes through app/i18n.py: {{ _("...") }} for a plain one, {% trans %}...{% endtrans %}
# for one with values or tags inside. "trimmed" folds line breaks inside a trans block into single spaces.
templates.env.add_extension("jinja2.ext.i18n")
templates.env.install_gettext_callables(i18n.gettext, i18n.ngettext, newstyle=True)
templates.env.policies["ext.i18n.trimmed"] = True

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
    return i18n.ltr(("-" if n < 0 else "") + "₹" + s)


def dt(v, year=True):
    """A date for people in India. Times are stored in UTC, so a late-evening event is shown on the right day."""
    if isinstance(v, datetime):
        v = v + timedelta(hours=5, minutes=30)
    return i18n.day(v, year) if v else ""


def badge(text, tone=None):
    text = str(text or "")
    tone = tone or ("bad" if text.startswith("failed") else "muted" if text.startswith("skipped") else TONES.get(text, ""))
    return Markup('<span class="badge %s">%s</span>') % (tone, i18n.gettext(text))


def link(href, text):
    return Markup('<a href="%s">%s</a>') % (href, text)


def lines(*parts):
    """Stack short lines in one table cell."""
    return Markup("<br>").join(escape(p) for p in parts if p not in (None, ""))


def lang_url(request, code: str) -> str:
    """This page again, in another language."""
    return str(request.url.include_query_params(lang=code).replace(scheme="", netloc=""))


def _script_words():
    """Every sentence the scripts ask for with T('...'), read once from the script files."""
    here = os.path.join(os.path.dirname(__file__), "static", "js")
    words = set(choices.WORK_FIELD)                       # the map's pop-ups show a person's kind of work
    for name in sorted(os.listdir(here)):
        if name.endswith(".js"):
            with open(os.path.join(here, name), encoding="utf-8") as f:
                words.update(i18n.script_words(f.read()))
    return sorted(words)


SCRIPT_WORDS = _script_words()


def js_text():
    """What the scripts need in the reader's language: only the sentences that differ from English, so English pages carry nothing."""
    if i18n.current() == "en":
        return {}
    return {w: i18n.gettext(w) for w in SCRIPT_WORDS if i18n.gettext(w) != w}


def shown_as(options) -> dict:
    """{stored value: what the reader sees} for the options that read differently in their language, for controls
    that are drawn by a script (the chips for languages). What is stored stays in English."""
    return {o: i18n.gettext(o) for o in options or [] if isinstance(o, str) and i18n.gettext(o) != o}


def t(text):
    """A stored sentence (an option, a step's title) in the reader's language. Empty stays empty."""
    return i18n.gettext(text) if isinstance(text, str) and text else text


templates.env.filters.update(inr=inr, dt=dt, discreet=discreet, t=t, tl=i18n.listed, ltr=i18n.ltr)


def vow_contact() -> str:
    """VOW's own WhatsApp number for anyone who needs a person, as "9198...", or "" until the owner gives one
    (Prices and limits, or CONTACT_WHATSAPP). A page asks for it where it says "message VOW"."""
    from .db import SessionLocal
    from .services import rates
    with SessionLocal() as db:
        return rates.text(db, "contact_whatsapp")


def wa_link(number, text="") -> str:
    """A link that opens WhatsApp on this number with the words already typed."""
    from urllib.parse import quote
    return f"https://wa.me/{number}" + (f"?text={quote(text)}" if text else "")


def _globals():
    from . import geo, visible, why
    from .onboarding import public_facts
    from .services.photos import photo_url
    return dict(choices=choices, settings=settings, asset_v=str(int(time.time())), badge=badge, photo_url=photo_url,
                sends_photos=visible.sends_photos, on_app=visible.on_app, vow_contact=vow_contact, wa_link=wa_link,
                public_facts=public_facts, page_colour=PAGE, why_lines=why.lines, lang=i18n.current, text_dir=i18n.direction,
                languages=i18n.LANGUAGES, lang_names=i18n.NAMES, lang_url=lang_url, js_text=js_text, shown_as=shown_as, cities_url="/api/cities.json?n=" + str(len(geo.SPOT)))


templates.env.globals.update(_globals())


def flash(request, msg, kind="ok"):
    request.session["flash"] = request.session.get("flash", []) + [[kind, msg]]


def render(request, name, status_code=200, **ctx):
    ctx["flashes"] = request.session.pop("flash", [])
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)
