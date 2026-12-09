"""Redraw the product's pictures from code, in the colours of the stylesheet.

    python scripts/art/make.py

Writes into app/static/img: now-day.jpg (the beach picture on the home page), icon-192.png and icon-512.png (the app
icon), and share.jpg (the picture a link shows when it is shared). old-gray.jpg is a finished picture and stays as it is.
Needs Playwright with a Chrome it can start and Pillow; neither is needed to run the site, so this is a desk job.
"""
import io
import pathlib
import sys

from PIL import Image
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
IMG = HERE.parent.parent / "app" / "static" / "img"
sys.path.insert(0, str(HERE))
from beach import svg_beach  # noqa: E402

INK, PAGE, CORAL = "#142F34", "#F0EFE9", "#E8997B"

# the favicon's ring and stone on a full square of deep sea, kept inside the middle so a phone can round the corners
ICON = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="{INK}"/>'
        f'<g transform="translate(32 33) scale(.78) translate(-32 -32)"><circle cx="32" cy="39" r="12.5" fill="none" stroke="{PAGE}" stroke-width="8"/>'
        f'<polygon points="25.5,9 38.5,9 43.5,15.5 32,27.5 20.5,15.5" fill="{CORAL}"/>'
        f'<path d="M20.5,15.5H43.5" stroke="{INK}" stroke-width="2" fill="none"/></g></svg>')


def shot(page, html=None, url=None, size=(1400, 1400)):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    if url:
        page.goto(url)
    else:
        page.set_content(f'<body style="margin:0">{html}</body>')
    page.wait_for_timeout(400)
    return Image.open(io.BytesIO(page.screenshot())).convert("RGB")


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        shot(page, html=svg_beach()).resize((1100, 1100), Image.LANCZOS).save(IMG / "now-day.jpg", quality=88, optimize=True)
        for n in (192, 512):
            shot(page, html=ICON.replace("<svg ", f'<svg width="{n}" height="{n}" ', 1), size=(n, n)).save(IMG / f"icon-{n}.png", optimize=True)
        shot(page, url=(HERE / "share.html").as_uri(), size=(1200, 630)).save(IMG / "share.jpg", quality=88, optimize=True)
        browser.close()
    for name in ("now-day.jpg", "icon-192.png", "icon-512.png", "share.jpg"):
        print(name, (IMG / name).stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
