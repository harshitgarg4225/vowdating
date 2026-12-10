"""Three checks the tests cannot do, because they need a browser: is any page wider than the phone, is any page
still partly in English when it is read in another language, and is a word in a heading cut in two?

    python scripts/pagecheck.py width http://127.0.0.1:8000 --member <token>
    python scripts/pagecheck.py width http://127.0.0.1:8000 --member <token> --widths 320,360 --langs en,ta,ur
    python scripts/pagecheck.py words http://127.0.0.1:8000 --member <token> --lang ta
    PAGECHECK_PASSWORD=... python scripts/pagecheck.py width http://127.0.0.1:8000 --partner sharma@example.com
    PAGECHECK_PASSWORD=... python scripts/pagecheck.py words http://127.0.0.1:8000 --partner sharma@example.com --lang pa
    PAGECHECK_PASSWORD=... python scripts/pagecheck.py heads http://127.0.0.1:8000 --partner sharma@example.com

`width` opens every page a visitor or member meets in each language, tries it at each width and lists the pages that
are wider than the screen, with the elements that stick out past either edge (the language menu is opened first: in
Urdu it once hung off the right of the screen, where a right-to-left page cannot scroll). The widths are 320, 360 and 390 px and one pixel above
every breakpoint in the stylesheet, because a rule that fixes the narrowest phone can hide the same fault one step up:
"Ask for options and a price" ran 17 px past a 360 px screen while 320 and 390 both passed. Each page is loaded once
and the window is then resized, so trying more widths costs little.
`words` opens the same pages in one language and lists every piece of text that still has English letters in it,
after leaving out what stays as typed in every language (VOW, WhatsApp, city names, codes).
`heads` opens the same pages in each language at 320, 360 and 390 px and lists every heading in which one word runs
over two lines. A word longer than its line is broken rather than allowed to widen the page, so `width` passes while
the heading reads badly: in Tamil "Your clients" is one word of seventeen letters. A heading that fails wants a
smaller size on phones in that language, or shorter words in its translation.

`--partner` signs in as a matchmaker and checks what a reseller meets instead: the pitch, the log-in pages and every
screen of the dashboard, found by following the links a reseller can tap (two of each kind: two clients, two
biodatas, two network profiles). The dashboard is also tried at 1024 and 1280 px, because resellers sit at laptops
too. The password is read from PAGECHECK_PASSWORD so it is not left in the shell's history. Use a matchmaker who has
clients, uploads, introductions and sales (the tests make two), or the screens are mostly empty.

All three exit with 1 when they find something, so they can gate a change. Run them against a local copy started with
SEED_DEMO=1, never the live site: a member's page opened in a language saves that language on the member. `--member`
is the token in a test member's own address (/me/<token>). They need Playwright, which is not in requirements.txt
because the product does not: `pip install playwright && playwright install chromium`.
Without a connection the browser cannot fetch Satoshi and measures with its own font, so widths are a little off.
"""
import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

LANGS = ["en", "hi", "pa", "bn", "mr", "te", "ta", "gu", "ur", "kn", "or", "ml"]
STEPS = ["gender", "religion", "height_cm", "diet", "annual_income_lpa", "dob", "siblings", "language", "about"]
SERVICES = ["match_enquiry", "kundli_matching", "pandit_booking", "musical_pheras", "live_singers", "sufi"]
KEEP = {"VOW", "WhatsApp", "Google", "UPI", "OpenStreetMap", "GeoNames", "Creative", "Commons", "Attribution", "Claude", "Anthropic",
        "STOP", "pause", "still", "looking", "Leaflet", "PDF", "JPG", "PNG", "AI", "cm", "km", "DD", "MM", "YYYY", "CA", "CS", "MBBS", "LLB",
        "https", "http", "www", "com", "upi", "in", "me", "start", "ref", "ID", "Rs", "ITR", "WebP", "Word", "docx", "MB"}
TYPED = re.compile(r"\S+@\S+|https?://\S+|(?<![\w/])/[a-z][\w/.-]*|\b(?=[A-Z0-9]*\d)[A-Z0-9]{4,}\b")   # an address, a link, a profile code
SKIP = re.compile(r"[?&]lang=|\.(png|jpe?g|webp|svg|ico|pdf|csv|vcf)(\?|$)|/file$|/export|/feed")
WIDE = """() => { const w = window.innerWidth;
  for (const d of document.querySelectorAll('details.lang')) d.open = true;     // the language menu is measured open
  const clipped = e => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) {
      if (/(hidden|clip|auto|scroll)/.test(getComputedStyle(p).overflowX)) return true } return false };
  const bad = [...document.querySelectorAll('body *')].filter(e => {
      if (e.closest('.leaflet-container,.skip,svg,.gallery,[style*=overflow]')) return false;
      const b = e.getBoundingClientRect();
      return b.width > 0 && b.height > 0 && (b.right > w + 1 || b.left < -1) && getComputedStyle(e).position !== 'fixed' && !clipped(e) });
  return { page: document.documentElement.scrollWidth, screen: w,
           bad: bad.slice(0, 4).map(e => e.tagName.toLowerCase() + '.' + String(e.className || '').slice(0, 24) + ': ' + (e.textContent || '').trim().slice(0, 28)) } }"""
CUT = """() => { const out = [];
  for (const h of document.querySelectorAll('h1, h2, h3')) {
    if (!h.offsetParent) continue;
    const walk = document.createTreeWalker(h, NodeFilter.SHOW_TEXT);
    for (let n = walk.nextNode(); n; n = walk.nextNode()) { const re = /\\S+/g; let m;
      while ((m = re.exec(n.data))) {
        if (m[0].includes('-')) continue;                       // after a hyphen a line may end
        const r = document.createRange(); r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length);
        const lines = new Set([...r.getClientRects()].filter(q => q.width > 0).map(q => Math.round(q.top)));
        if (lines.size > 1) out.push(h.tagName.toLowerCase() + ' ' + m[0]) } } }
  return out }"""
TEXT = """() => { const out = []; const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const shown = e => { for (let p = e; p && p !== document.body; p = p.parentElement) { const s = getComputedStyle(p);
      if (s.display === 'none' || s.visibility === 'hidden' || p.hidden) return false;
      if (p.matches('script,style,svg,.leaflet-container,.langmenu,noscript,template')) return false } return true };
  for (let n = w.nextNode(); n; n = w.nextNode()) { const t = n.textContent.replace(/\\s+/g, ' ').trim();
      if (t && /[A-Za-z]{2}/.test(t) && shown(n.parentElement)) out.push(t) }
  return out }"""


def pages(base, token):
    """Every page worth opening: what a visitor meets, then a member's own pages and the first pick on them."""
    out = ["/", "/start", "/signin", "/services", "/privacy", "/partners"] + [f"/services/{k}" for k in SERVICES]
    try:                                            # one page of a city, when a city has members: a search can land there
        city = re.search(r"/singles/[^<\s]+", urllib.request.urlopen(base + "/sitemap.xml", timeout=10).read().decode("utf-8", "replace"))
        out += [city.group(0)] if city else []
    except OSError:
        pass
    if token:
        me = f"/me/{token}"
        out += [me] + [f"{me}/{p}" for p in ("explore", "map", "you", "invite", "upgrade", "details", "leave", "services")]
        out += [f"{me}/services/{k}" for k in ("match_enquiry", "pandit_booking")] + [f"/start/{k}?edit=1" for k in STEPS]
        try:                                        # the first pick's own page and its report form, if there is one
            html = urllib.request.urlopen(base + me, timeout=10).read().decode("utf-8", "replace")
            for kind in ("profile", "report", "match"):
                m = re.search(rf"{re.escape(me)}/{kind}/(\d+)", html)
                if m:
                    out.append(f"{me}/{kind}/{m.group(1)}")
        except OSError:
            pass
    return out


def sign_in(br, base, email, password):
    """A matchmaker's session on the copy under test, to open the dashboard with in every language."""
    ctx = br.new_context(viewport={"width": 390, "height": 844})
    pg = ctx.new_page()
    pg.goto(base + "/login?lang=en", wait_until="load")
    pg.fill("#email", email)
    pg.fill("#password", password)
    pg.click("form[action='/login'] button[type=submit]")
    pg.wait_for_load_state("load")
    if "/partner" not in pg.url:
        sys.exit(f"could not sign in as {email}: landed on {pg.url.replace(base, '')} (is PAGECHECK_PASSWORD set?)")
    return ctx, pg


def reseller_pages(pg, base):
    """The dashboard's screens, found the way a reseller finds them: by following links, at most two of each kind.
    Every change in the dashboard is a form that is sent, so following links changes nothing."""
    out, kinds, queued, queue = [], {}, {"/partner"}, ["/partner"]
    while queue and len(out) < 90:
        path = queue.pop(0)
        try:
            r = pg.goto(base + path, wait_until="load")
        except Exception:                                          # a link that starts a download
            continue
        if not r or r.status != 200 or "text/html" not in (r.headers.get("content-type") or "") or not re.match(r"/(partner|account)", pg.url.replace(base, "")):
            continue
        out.append(path)
        for href in pg.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))"):
            href = (href or "").split("#")[0]
            if not re.match(r"/(partner|account)(/|\?|$)", href) or SKIP.search(href) or href in queued:
                continue
            kind = re.sub(r"\d+", "N", href.split("?")[0]) + "?" + "&".join(sorted(k.split("=")[0] for k in href.split("?")[1].split("&"))) if "?" in href \
                else re.sub(r"\d+", "N", href)
            if kinds.get(kind, 0) < 2:
                kinds[kind] = kinds.get(kind, 0) + 1
                queued.add(href)
                queue.append(href)
    return out


def widths():
    """The phones most members hold, and one pixel above each breakpoint: where a narrower rule has just stopped applying."""
    css = (Path(__file__).resolve().parent.parent / "app/static/css/vow.css").read_text(encoding="utf-8")
    return sorted({320, 360, 390} | {int(n) + 1 for n in re.findall(r"@media[^{]*max-width:\s*(\d+)px", css)})


def open_page(pg, base, path, lang):
    r = pg.goto(base + path + ("&" if "?" in path else "?") + "lang=" + lang, wait_until="load")
    pg.wait_for_timeout(250)
    return r.status if r else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("check", choices=["width", "words", "heads"])
    ap.add_argument("base", help="where the copy to check is running, e.g. http://127.0.0.1:8000")
    ap.add_argument("--member", default="", help="a member's token, to check their own pages too")
    ap.add_argument("--partner", default="", help="a matchmaker's email, to check the reseller's pages instead; password in PAGECHECK_PASSWORD")
    ap.add_argument("--widths", default="", help="screen widths in px; default 320, 360, 390 and one above each breakpoint in vow.css")
    ap.add_argument("--langs", default=",".join(LANGS))
    ap.add_argument("--lang", default="hi", help="for `words`: the language to read in")
    a = ap.parse_args()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("Playwright is not installed: pip install playwright && playwright install chromium")
    base, token, found = a.base.rstrip("/"), a.member, 0
    todo, state = pages(base, token), None
    with sync_playwright() as p:
        br = p.chromium.launch()
        if a.partner:
            ctx, pg = sign_in(br, base, a.partner, os.environ.get("PAGECHECK_PASSWORD", ""))
            todo = ["/partners", "/login", "/forgot"] + reseller_pages(pg, base)
            state = ctx.storage_state()
            ctx.close()
            print(f"as {a.partner}: {len(todo)} pages")
        if a.check == "width":
            sizes = [int(w) for w in a.widths.split(",") if w] or widths() + ([1024, 1280] if a.partner else [])
            for lang in [c for c in a.langs.split(",") if c]:
                pg = br.new_context(viewport={"width": sizes[0], "height": 780}, storage_state=state).new_page()
                for path in todo:
                    pg.set_viewport_size({"width": sizes[0], "height": 780})
                    if open_page(pg, base, path, lang) != 200:
                        continue
                    for width in sizes:
                        pg.set_viewport_size({"width": width, "height": 780})
                        pg.wait_for_timeout(60)
                        r = pg.evaluate(WIDE)
                        if r["bad"] or r["page"] > r["screen"] + 1:
                            found += 1
                            print(f"{lang} {width}px {path.replace(token, '<token>') if token else path}: page is {r['page']}px wide", r["bad"])
                pg.context.close()
            print(f"pages wider than the screen, tried at {', '.join(map(str, sizes))} px:", found)
        elif a.check == "heads":
            cut = {}                                             # (language, heading and word) -> the widths and a page it was seen on
            for lang in [c for c in a.langs.split(",") if c]:
                pg = br.new_context(viewport={"width": 320, "height": 780}, storage_state=state).new_page()
                for path in todo:
                    pg.set_viewport_size({"width": 320, "height": 780})
                    if open_page(pg, base, path, lang) != 200:
                        continue
                    for width in (320, 360, 390):
                        pg.set_viewport_size({"width": width, "height": 780})
                        pg.wait_for_timeout(60)
                        for word in pg.evaluate(CUT):
                            where = cut.setdefault((lang, word), [set(), path.replace(token, "<token>") if token else path])
                            where[0].add(width)
                pg.context.close()
            for (lang, word), (sizes, path) in sorted(cut.items()):
                print(f"{lang} {word}: cut at {', '.join(map(str, sorted(sizes)))} px, e.g. {path}")
            found = len(cut)
            print("headings with a word cut in two, tried at 320, 360, 390 px:", found)
        else:
            cities = set()
            try:
                for name in json.load(urllib.request.urlopen(base + "/api/cities.json", timeout=10)):
                    cities.update(re.findall(r"[A-Za-z]+", name))
            except (OSError, ValueError):
                print("could not read the city list, so city names will be listed too")
            pg = br.new_context(viewport={"width": 390, "height": 844}, storage_state=state).new_page()
            seen = set()
            for path in todo:
                if open_page(pg, base, path, a.lang) != 200:
                    continue
                left = []
                for t in pg.evaluate(TEXT):
                    words = [w for w in re.findall(r"[A-Za-z]+", TYPED.sub(" ", t)) if len(w) > 1 and w not in KEEP and w not in cities and not re.fullmatch(r"[A-Z0-9]{6,}", w)]
                    if words and t not in seen:
                        seen.add(t)
                        left.append(t)
                if left:
                    print(path.replace(token, "<token>") if token else path)
                    for t in left:
                        print("    ", t[:150])
                    found += len(left)
            print(f"pieces of text still in English when read in {a.lang}:", found,
                  "(names, what members typed and sentences not translated yet are all listed: read the list)")
        br.close()
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
