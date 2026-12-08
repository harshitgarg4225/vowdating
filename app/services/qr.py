"""QR codes drawn as inline SVG, so a link or a UPI payment can be scanned straight off a screen or a printout."""
import segno
from markupsafe import Markup


def svg(data: str, scale: int = 5) -> Markup:
    return Markup(segno.make(data, error="m").svg_inline(scale=scale, dark="#111111", light="#ffffff", border=2))
