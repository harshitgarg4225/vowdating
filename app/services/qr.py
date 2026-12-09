"""QR codes drawn as inline SVG, so a link or a UPI payment can be scanned straight off a screen or a printout."""
import io

import segno
from markupsafe import Markup

DARK = "#142F34"      # the ink colour; dark enough on white for any scanner


def svg(data: str, scale: int = 5) -> Markup:
    """-> an <svg> with both a size and a viewBox, so it shows at its own size and can also be stretched (for print)."""
    code = segno.make(data, error="m")
    width, height = code.symbol_size(scale=scale, border=2)
    drawn = code.svg_inline(scale=scale, dark=DARK, light="#ffffff", border=2, omitsize=True)
    return Markup(drawn.replace("<svg ", f'<svg width="{width}" height="{height}" role="img" aria-label="Code to scan" ', 1))


def png(data: str, scale: int = 16) -> bytes:
    """The same code as a picture file: one a partner can print, or send on WhatsApp."""
    out = io.BytesIO()
    segno.make(data, error="m").save(out, kind="png", scale=scale, border=3, dark=DARK, light="#ffffff")
    return out.getvalue()
