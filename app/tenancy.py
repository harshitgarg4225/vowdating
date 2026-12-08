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
    primary: str = "#EBFF57"       # lime: the pop colour
    accent: str = "#9EF8E8"        # mint: the second pop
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


def readable_on(hex_colour: str) -> str:
    """White text on dark colours, ink on light ones, so a partner's palette stays legible."""
    lin = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    r, g, b = (lin(int(hex_colour[i:i + 2], 16) / 255) for i in (1, 3, 5))
    return "#FFFFFF" if 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.30 else "#111111"


def _from_partner(p: Partner, base: str) -> Brand:
    return Brand(name=p.brand_name, tagline=p.tagline or Brand.tagline,
                 logo_text=(p.logo_text or p.brand_name[:1]).upper(),
                 primary=p.color_primary if HEX.match(p.color_primary or "") else Brand.primary,
                 accent=p.color_accent if HEX.match(p.color_accent or "") else Brand.accent,
                 base=base, partner=p)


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
