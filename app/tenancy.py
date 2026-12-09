"""Which brand is this request for: VOW itself, or a partner's white-label site?

A partner site is reached three ways, all showing the same pages:
  /p/<slug>                 works today, no DNS needed
  <slug>.vowdating.ai       once a wildcard DNS record points at the app
  their own domain          once it is saved as the partner's custom_domain
"""
import re
from dataclasses import dataclass

from fastapi import HTTPException

from .config import settings
from .models import Partner

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
RESERVED = {"www", "app", "api", "admin", "partner", "partners", "p", "static", "login", "join", "services"}


@dataclass
class Brand:
    name: str = "VOW"
    tagline: str = "Meet someone you would say your vows with."
    logo_text: str = "VOW"
    primary: str = "#70A1A6"       # turquoise: holds the page (solid on small shapes, a wash on big ones)
    accent: str = "#9BBBA7"        # sea green: says yes (verified, saved, open)
    signal: str = "#E8997B"        # coral: only what you tap, what you chose and what is new
    base: str = ""                 # URL prefix for links: "" or "/p/<slug>"
    partner: object = None

    @property
    def is_platform(self):
        return self.partner is None

    @property
    def home(self):
        return self.base or "/"

    @property
    def on_primary(self):
        return readable_on(self.primary)

    @property
    def on_accent(self):
        return readable_on(self.accent)

    @property
    def on_signal(self):
        return readable_on(self.signal)

    @property
    def vars(self):
        """The colours a page needs, as CSS variables. The washes are mixed here so every browser gets the same ones."""
        pairs = {"primary": self.primary, "on-primary": self.on_primary, "accent": self.accent, "on-accent": self.on_accent,
                 "signal": self.signal, "on-signal": self.on_signal, "primary-soft": tint(self.primary, WASH["primary"]),
                 "accent-soft": tint(self.accent, WASH["accent"]), "signal-soft": tint(self.signal, WASH["signal"])}
        return ";".join(f"--{k}:{v}" for k, v in pairs.items())

    @property
    def css(self):
        return ":root{" + self.vars + "}"


def readable_on(hex_colour: str) -> str:
    """White text on dark colours, ink on light ones, so a partner's palette stays legible."""
    lin = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    r, g, b = (lin(int(hex_colour[i:i + 2], 16) / 255) for i in (1, 3, 5))
    return "#FFFFFF" if 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.30 else INK


INK = "#142F34"                                                # deep sea: type, buttons, and text on any light colour
PAGE = "#F5EFE1"                                               # the warm white behind every page (--sand in the stylesheet)
WASH = {"primary": 30, "accent": 33, "signal": 34}             # how much colour is left in each wash, in percent


def tint(hex_colour: str, percent: int) -> str:
    """A colour mixed with white: the wash used on anything bigger than a button. Text on it is always ink."""
    mix = lambda c: round(255 - (255 - c) * percent / 100)  # noqa: E731
    return "#" + "".join(f"{mix(int(hex_colour[i:i + 2], 16)):02X}" for i in (1, 3, 5))


def signal_for(primary: str, accent: str) -> str:
    """What a partner's site taps with. Their own main colour, unless they kept VOW's pair: then VOW's coral."""
    return Brand.signal if (primary.upper(), accent.upper()) == (Brand.primary, Brand.accent) else primary


def look(primary: str, accent: str, **more) -> Brand:
    """A brand in two chosen colours, with anything that is not a colour falling back to VOW's."""
    primary = primary if HEX.match(primary or "") else Brand.primary
    accent = accent if HEX.match(accent or "") else Brand.accent
    return Brand(primary=primary, accent=accent, signal=signal_for(primary, accent), **more)


def _from_partner(p: Partner, base: str) -> Brand:
    return look(p.color_primary, p.color_accent, name=p.brand_name, tagline=p.tagline or Brand.tagline,
                logo_text=(p.logo_text or p.brand_name[:1]).upper(), base=base, partner=p)


def resolve_brand(request, db, slug: str | None = None, user=None) -> Brand:
    if slug:
        p = db.query(Partner).filter(Partner.slug == slug.lower()).first()
        owner = user and (user.role == "admin" or user.partner_id == getattr(p, "id", None))
        if not p or (p.status != "active" and not owner):
            raise HTTPException(404, "This page does not exist.")
        return _from_partner(p, f"/p/{p.slug}")
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(":")[0].lower()
    if host and host not in (settings.base_domain, "www." + settings.base_domain):
        q = db.query(Partner).filter(Partner.status == "active")
        suffix = "." + settings.base_domain
        p = q.filter(Partner.slug == host[: -len(suffix)]).first() if host.endswith(suffix) else None
        p = p or q.filter(Partner.custom_domain == host).first()
        if p:
            return _from_partner(p, "")
    return Brand()


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:40]
