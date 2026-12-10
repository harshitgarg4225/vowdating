"""Why a person is shown to a member, said in that member's language.

The picks engine stores its reasons as facts: which of the member's wishes this person meets, which they do not, and
what the two have in common. The sentences are made here, when the card is drawn, so the same pick reads in Hindi for
one member and in Tamil for another, and a change of wording never needs old picks rewritten.

Picks made before December 2026 hold a finished English sentence instead. `lines` passes those through to someone
reading English and says nothing to anyone else: the card's facts are still there, and one English line on a Hindi page
helps nobody.
"""
import json

from . import i18n, prefs
from .i18n import _, _n


def pack(liked=False, met=(), missed=(), wish=(), wish_no=(), also=()) -> str:
    """The facts behind one pick, as the text kept in Pick.reasons."""
    return json.dumps({"liked": bool(liked), "met": list(met), "missed": list(missed), "wish": list(wish),
                       "wish_no": list(wish_no), "also": list(also)}, separators=(",", ":"))


def from_wish(rule) -> str:
    """One thing the member wrote in their own words, as a few words: ["veg", ""] -> "vegetarian"."""
    kind, value = (list(rule) + [""])[:2]
    said = {"veg": _("vegetarian"), "nonveg": _("eats non-vegetarian food"), "no_smoke": _("does not smoke"),
            "no_drink": _("does not drink"), "manglik_no": _("not manglik"), "manglik_yes": _("manglik"),
            "with_parents": _("lives with parents"), "never_married": _("never married"), "moves": _("open to moving"),
            "settled": _("well settled"), "own_home": _("has their own home"), "working": _("working"), "tall": _("tall")}
    if kind in said:
        return said[kind]
    if kind == "family":
        return _("%(kind)s family", kind=_(value).lower())
    if kind == "studied":
        return _("studied to %(level)s or beyond", level=_(value))
    if kind == "religion":
        return _(value)
    if kind == "language":
        return _("speaks %(language)s", language=_(value))
    if kind == "work":
        return _("works in %(field)s", field=_(value).lower())
    if kind == "city":
        return _("lives in or is from %(city)s", city=value)
    if kind == "abroad":
        return _("open to life abroad")
    return _("mentions %(word)s", word=value)


def in_common(code, detail, neutral=False) -> str:
    """One thing the two share (or do not), from agents/matchmaker.score. `neutral` speaks about the two of them, for
    a matchmaker reading it; otherwise it speaks to the member."""
    if code == "gap":
        if not detail:
            return _("Same age.") if neutral else _("You are the same age.")
        return _n("%(n)s year apart.", "%(n)s years apart.", detail) if neutral else \
            _n("You are %(n)s year apart.", "You are %(n)s years apart.", detail)
    if code == "same_city":
        return _("Both in %(city)s.", city=detail) if neutral else _("You both live in %(city)s.", city=detail)
    if code == "move_one":
        return _("Different cities, one is open to moving.") if neutral else \
            _("You live in different cities, and one of you is open to moving.")
    if code == "move_none":
        return _("Different cities, neither has said they would move.") if neutral else \
            _("You live in different cities, and neither of you has said you would move.")
    if code == "same_diet":
        return _("Same food habits: %(diet)s.", diet=_(detail).lower())
    if code == "diet_differs":
        return _("One is vegetarian and the other is not.") if neutral else _("One of you is vegetarian and the other is not.")
    if code == "timeline":
        return _("Same timeline for settling down: %(when)s.", when=_(detail))
    if code == "language":
        return _("They share a language.") if neutral else _("You share a language.")
    if code == "kundli_check":
        return _("Kundli matters to one of them and manglik status differs: check first.") if neutral else \
            _("Kundli matters to one of you and your manglik status differs. Worth checking first.")
    if code == "kundli_offer":
        return _("Kundli matters to one of them.") if neutral else _("Kundli matters to one of you.")
    if code == "verified_both":
        return _("Both incomes are verified.")
    return ""


def lines(reasons, neutral=False, most=2) -> list:
    """The reasons for one pick as short sentences, the strongest first. `most` is how many shared facts to add."""
    text = (reasons or "").strip()
    if not text.startswith("{"):
        return [text] if text and i18n.current() == "en" else []
    try:
        r = json.loads(text)
    except ValueError:
        return []
    out = []
    if r.get("liked"):
        out.append(_("They have already said yes to this profile.") if neutral else _("They have already said yes to you."))
    met = [prefs.phrase(c) for c in r.get("met", [])]
    if met:
        out.append(_fill(neutral, "fits", met))
    wish = [from_wish(x) for x in r.get("wish", [])]
    if wish:
        out.append(_fill(neutral, "words", wish))
    missed = [prefs.phrase(c) for c in r.get("missed", [])] + [from_wish(x) for x in r.get("wish_no", [])]
    if missed:
        out.append(_fill(neutral, "not", missed))
    out += [s for s in (in_common(code, detail, neutral) for code, detail in r.get("also", [])[:most]) if s]
    return out


def _fill(neutral, which, things) -> str:
    listed = i18n.joined(t for t in things if t)
    if which == "fits":
        return _("Fits what their client asked for: %(things)s.", things=listed) if neutral else _("Fits what you asked for: %(things)s.", things=listed)
    if which == "words":
        return _("From the client's own words: %(things)s.", things=listed) if neutral else _("From your own words: %(things)s.", things=listed)
    return _("Not what was asked for: %(things)s.", things=listed) if neutral else _("Not what you asked for: %(things)s.", things=listed)


def text(reasons, neutral=False) -> str:
    return " ".join(lines(reasons, neutral))
