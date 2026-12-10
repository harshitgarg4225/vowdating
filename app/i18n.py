"""Languages. Every sentence the product shows goes through here and comes back in the reader's language.

    _("Create your profile")                                   a plain sentence
    _("%(n)s of %(m)s profiles left", n=1, m=16)               with values (a real percent sign is written %%)
    _n("%(n)s friend joined", "%(n)s friends joined", n)       one or many

The English sentence is the key. app/locales/<code>.json maps it to that language; a sentence that is not there yet
is shown in English, so a half-translated language still works. en.json exists only to reword a stored value for
display. Templates use the same catalogue through Jinja's own {% trans %} and _() (see ui.py).

The language of a request is kept in a context variable, set by the middleware in main.py from, in order:
?lang=xx in the address (which is then remembered in a cookie), the cookie, the browser's own list, English.
Code that runs outside a request (a morning engine writing to a member) wraps itself in `speaking(code)`.

This module imports nothing from the app, so anything may import it.
"""
import contextvars
import json
import os
import re
from contextlib import contextmanager

# code, the language's own name (shown in the switch), its English name. Order: English, then by number of speakers
# in India, with Punjabi moved up next to Hindi because VOW started there.
LANGUAGES = [("en", "English", "English"), ("hi", "हिन्दी", "Hindi"), ("pa", "ਪੰਜਾਬੀ", "Punjabi"), ("bn", "বাংলা", "Bengali"),
             ("mr", "मराठी", "Marathi"), ("te", "తెలుగు", "Telugu"), ("ta", "தமிழ்", "Tamil"), ("gu", "ગુજરાતી", "Gujarati"),
             ("ur", "اردو", "Urdu"), ("kn", "ಕನ್ನಡ", "Kannada"), ("or", "ଓଡ଼ିଆ", "Odia"), ("ml", "മലയാളം", "Malayalam")]
CODES = [code for code, _, _ in LANGUAGES]
NAMES = {code: own for code, own, _ in LANGUAGES}
RTL = {"ur"}                       # written right to left; base.html sets dir="rtl" for these
COOKIE = "vow_lang"
HERE = os.path.join(os.path.dirname(__file__), "locales")

_VALUES = re.compile(r"%\((\w+)\)s")
_lang = contextvars.ContextVar("vow_lang", default="en")
CATALOG: dict[str, dict] = {}


def fits(key: str, value: str) -> bool:
    """A translation must carry the same %(values)s as its sentence, or filling them in would fail. Such a one is
    left out (the English shows) and `python scripts/i18n.py check` names it."""
    if "%" not in key:
        return True
    return sorted(_VALUES.findall(key)) == sorted(_VALUES.findall(value))


def load():
    """Read every catalogue from disk. Called once at import; tests call it again after writing a file."""
    CATALOG.clear()
    for code in CODES:
        path = os.path.join(HERE, code + ".json")
        try:
            with open(path, encoding="utf-8") as f:
                CATALOG[code] = {k: v for k, v in json.load(f).items() if isinstance(v, str) and v and fits(k, v)}
        except (OSError, ValueError):
            CATALOG[code] = {}


def current() -> str:
    return _lang.get()


def use(code: str):
    """Switch this request (or task) to a language. -> a token for `reset`."""
    return _lang.set(code if code in CODES else "en")


def reset(token):
    _lang.reset(token)


@contextmanager
def speaking(code: str):
    """`with speaking("pa"): ...` for code that writes to one person outside their own request."""
    token = use(code or "en")
    try:
        yield
    finally:
        reset(token)


def direction() -> str:
    return "rtl" if current() in RTL else "ltr"


LRM = "\u200e"   # left-to-right mark: nobody sees it, and what stands beside it keeps its left-to-right order


def ltr(text) -> str:
    """Something that must keep its own order on a page read right to left: "₹500", "-₹500", "+919876543210",
    "/p/your-name", a file's name. After an Urdu word a browser takes digits for Arabic numbers and moves "₹", "+", "-"
    and "/" to their far side ("500₹", "919876543210+"). On such a page a mark no one sees goes on each side of the
    text; on every other page nothing is added."""
    text = str(text or "")
    return f"{LRM}{text}{LRM}" if text and current() in RTL else text


def gettext(text: str) -> str:
    """The sentence in the current language, or itself. This is what Jinja calls."""
    return CATALOG.get(current(), {}).get(text, text)


def ngettext(one: str, many: str, n) -> str:
    try:
        single = int(n) == 1
    except (TypeError, ValueError):
        single = False
    return gettext(one if single else many)


def _(text: str, **values) -> str:
    """For Python code: translate, then fill in the values. The result is plain text; a template escapes it as usual."""
    out = gettext(text)
    try:
        return out % values if values else out.replace("%%", "%")
    except (KeyError, ValueError, TypeError):            # a translation with a broken placeholder must never break a page
        return text % values if values else text.replace("%%", "%")


def _n(one: str, many: str, n, **values) -> str:
    out = ngettext(one, many, n)
    values.setdefault("n", n)
    try:
        return out % values
    except (KeyError, ValueError, TypeError):
        return (one if n == 1 else many) % values


def stored(text, patterns=()) -> str:
    """A note a machine wrote into the database in English ("Opened profile K7Q2"), said in the reader's language.
    `patterns` lists what the machine can have written: a sentence as it stands, or (compiled pattern with named
    groups, the sentence with %(name)s) for one that carries a value. A note made of several of them is done piece
    by piece; anything else, such as what a person typed, is left as it is."""
    text = str(text or "")
    if not text or current() == "en":
        return text
    whole = CATALOG.get(current(), {}).get(text)
    if whole:
        return whole
    for item in patterns:
        if isinstance(item, str):
            text = text.replace(item, gettext(item))
        else:
            rx, sentence = item
            text = rx.sub(lambda m, sentence=sentence: _(sentence, **m.groupdict()), text)
    return text


def N_(text: str) -> str:
    """Marks a sentence that is stored now and translated later, where it is shown (step titles, option lists)."""
    return text


MONTHS = [N_("Jan"), N_("Feb"), N_("Mar"), N_("Apr"), N_("May"), N_("Jun"), N_("Jul"), N_("Aug"), N_("Sep"), N_("Oct"), N_("Nov"), N_("Dec")]


def day(d, year: bool = True) -> str:
    """A date as people write it, "09 Dec 2026" (or "09 Dec"), with the month in the reader's language."""
    if not d:
        return ""
    return f"{d.day:02d} {gettext(MONTHS[d.month - 1])}" + (f" {d.year}" if year else "")


def listed(text: str) -> str:
    """A stored list ("Hindi, English"; "Roka; Hindi; This month") with each part in the reader's language. Parts
    that are not ours to translate (a city, a company, what someone typed) stay as they are."""
    if not isinstance(text, str) or not text:
        return text
    whole = gettext(text)
    if whole != text:
        return whole
    for sep in ("; ", ", "):
        if sep in text:
            return joined((gettext(part) for part in text.split(sep)), sep)
    return text


MARKS = {"ur": {", ": "، ", "; ": "؛ "}}     # the comma and semicolon a language puts between the things in a list, where it has its own


def joined(parts, sep: str = ", ") -> str:
    """Things put into one list the way the reader writes a list: "Hindi, English", and in Urdu "ہندی، انگریزی"."""
    return MARKS.get(current(), {}).get(sep, sep).join(str(p) for p in parts)


def choose(asked: str = "", cookie: str = "", accept: str = "") -> str:
    """Which language a request should get. `accept` is the browser's Accept-Language header."""
    for code in (asked, cookie):
        if code in CODES:
            return code
    for part in (accept or "").split(","):
        code = part.split(";")[0].strip().lower().split("-")[0]
        if code in CODES:
            return code
    return "en"


def script_words(src: str) -> list:
    """The sentences a script asks for: every string inside the first argument of T(...)."""
    out, start = [], 0
    while True:
        at = src.find("T(", start)
        if at < 0:
            return out
        start = i = at + 2
        if at and (src[at - 1].isalnum() or src[at - 1] in "_$."):
            continue
        depth = 0
        while i < len(src):
            c = src[i]
            if c in "'\"":
                j = i + 1
                while j < len(src) and src[j] != c:
                    j += 2 if src[j] == "\\" else 1
                out.append(src[i + 1:j])
                i = j + 1
                continue
            if c in "([{":
                depth += 1
            elif c in ")]}":
                if depth == 0:
                    break
                depth -= 1
            elif c == "," and depth == 0:
                break
            i += 1


def coverage(code: str, keys) -> float:
    """How much of `keys` this language has, 0..1."""
    keys = list(keys)
    have = CATALOG.get(code, {})
    return 1.0 if code == "en" or not keys else sum(1 for k in keys if k in have) / len(keys)


load()
