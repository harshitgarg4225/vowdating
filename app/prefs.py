"""What a member wants in a partner.

They pick up to three criteria from this list, or write one thing in their own words (or both).
Each criterion is one small screen in onboarding and one check in the recommender.
"""
import json

from . import geo
from .choices import DIET, F, FAMILY_TYPE, LANGUAGES, MARITAL, RELIGION, TOP_CITIES, WORK_FIELD
from .i18n import N_, _

MAX_CRITERIA = 3
EDU_RANK = {"Diploma": 0, "Bachelors": 1, "Masters": 2, "Professional (CA, CS, MBBS, LLB)": 2, "Doctorate": 3}
VEG = {"Vegetarian", "Vegan", "Jain"}

# key -> (chip label, question on its own screen, fields)
CRITERIA = {
    "age": ("Age", "What age should they be?", [
        F("min", "From", "number", min=18, max=80, required=True), F("max", "To", "number", min=18, max=80, required=True)]),
    "city": ("Where they live", "Where should they live?", [
        F("mode", "Pick one", "select", options=["Same city as me", "My city, or willing to move here", "These cities"],
          required=True, ui="cards"),
        F("cities", "Which cities?", ui="tags", suggest="cities", top=TOP_CITIES, placeholder="Type a city",
          show_when="mode=These cities")]),
    "religion": ("Religion", "Which religion?", [
        F("religion", "Religion", "select", options=RELIGION[:-1], required=True, ui="cards"),
        F("same_community", "Same community as mine too", "checkbox")]),
    "education": ("Education", "How far should they have studied?", [
        F("min", "At least", "select", options=["Bachelors", "Masters", "Doctorate"], required=True)]),
    "work": ("Profession", "What field should they work in?", [
        F("field", "Works in", "select", options=WORK_FIELD, required=True)]),
    "income": ("Income", "What should they earn, at least?", [
        F("min_lpa", "At least", "number", min=1, max=5000, required=True, ui="amount", unit="lakh a year",
          quick=[5, 10, 15, 25, 40])]),
    "height": ("Height", "How tall should they be?", [
        F("min_cm", "At least (cm)", "number", min=120, max=230), F("max_cm", "At most (cm)", "number", min=120, max=230)]),
    "diet": ("Diet", "What should they eat?", [F("diet", "Diet", "select", options=DIET, required=True)]),
    "habits": ("No smoking or drinking", "Smoking and drinking", [
        F("rule", "They should be", "select", options=["A non-smoker", "A non-drinker", "Both"], required=True)]),
    "marital": ("Marital status", "Which marital status?", [F("status", "Status", "select", options=MARITAL, required=True)]),
    "language": ("Mother tongue", "Which language should they speak?", [
        F("language", "Language", required=True, quick=LANGUAGES[:10], placeholder="Or type another")]),
    "family": ("Family type", "What kind of family?", [F("type", "Family", "select", options=FAMILY_TYPE, required=True)]),
    "kundli": ("Kundli", "What about kundli?", [
        F("rule", "Pick one", "select", options=["Should not be manglik", "Should be manglik", "Kundli must match"], required=True)]),
}

# criteria answered with two thumbs on one track instead of two number boxes
RANGES = {
    "age": dict(lo="min", hi="max", min=18, max=65, format="plain", say=N_("%(lo)s to %(hi)s years")),
    "height": dict(lo="min_cm", hi="max_cm", min=137, max=203, format="height", lo_label="4 ft 6 in", hi_label="6 ft 8 in"),
}


def starting_range(key, viewer) -> dict:
    """Where the two thumbs sit before the member moves them: a sensible span for who they are looking for."""
    wants_man = (viewer.looking_for or "").endswith("man") and not (viewer.looking_for or "").endswith("woman")
    if key == "height":
        return {"min_cm": 168, "max_cm": 188} if wants_man else {"min_cm": 152, "max_cm": 170}
    age = viewer.age or 28
    lo, hi = (age - 1, age + 6) if wants_man else (age - 6, age + 1)
    return {"min": max(21 if wants_man else 18, lo), "max": min(65, max(hi, lo + 2))}


def load(profile) -> list:
    try:
        items = json.loads(profile.pref_criteria or "[]")
    except ValueError:
        return []
    return [c for c in items if isinstance(c, dict) and c.get("key") in CRITERIA]


def save(profile, items):
    profile.pref_criteria = json.dumps(items[:MAX_CRITERIA])


def feet(cm) -> str:
    inches = round(cm / 2.54)
    return _("%(ft)s ft %(inch)s in", ft=inches // 12, inch=inches % 12)


def phrase(c):
    """One criterion as a few words that sit inside a sentence, in the reader's language: "age 26 to 32", "vegetarian",
    "works in tech". None when the member picked the criterion but has not filled it in yet."""
    k = c.get("key")
    if k == "age" and c.get("min"):
        return _("age %(lo)s to %(hi)s", lo=c["min"], hi=c.get("max") or c["min"])
    if k == "city" and c.get("mode"):
        if c["mode"] == "These cities" and c.get("cities"):
            return _("lives in %(cities)s", cities=c["cities"])
        return {"Same city as me": _("same city as me"), "My city, or willing to move here": _("my city, or willing to move here"),
                "These cities": None}.get(c["mode"], c["mode"])
    if k == "religion" and c.get("religion"):
        return _(c["religion"]) + (_(", same community") if c.get("same_community") else "")
    if k == "education" and c.get("min"):
        return _("%(level)s or higher", level=_(c["min"]))
    if k == "work" and c.get("field"):
        return _("works in %(field)s", field=_(c["field"]).lower())
    if k == "income" and c.get("min_lpa"):
        return _("earns ₹%(lakh)s lakh a year or more", lakh=f"{c['min_lpa']:g}" if isinstance(c["min_lpa"], float) else c["min_lpa"])
    if k == "height" and (c.get("min_cm") or c.get("max_cm")):
        if c.get("min_cm") and c.get("max_cm"):
            return _("height %(lo)s to %(hi)s", lo=feet(c["min_cm"]), hi=feet(c["max_cm"]))
        return _("height %(lo)s or more", lo=feet(c["min_cm"])) if c.get("min_cm") else _("height up to %(hi)s", hi=feet(c["max_cm"]))
    if k == "diet" and c.get("diet"):
        return _(c["diet"]).lower()
    if k == "habits" and c.get("rule"):
        return {"A non-smoker": _("a non-smoker"), "A non-drinker": _("a non-drinker"), "Both": _("neither smokes nor drinks")}.get(c["rule"], c["rule"])
    if k == "marital" and c.get("status"):
        return _(c["status"]).lower()
    if k == "language" and c.get("language"):
        return _("speaks %(language)s", language=_(c["language"]))
    if k == "family" and c.get("type"):
        return _("%(kind)s family", kind=_(c["type"]).lower())
    if k == "kundli" and c.get("rule"):
        return {"Should not be manglik": _("should not be manglik"), "Should be manglik": _("should be manglik"),
                "Kundli must match": _("kundli must match")}.get(c["rule"], c["rule"])
    return None


def describe(c) -> str:
    """One criterion on a line of its own, for the member's own page and the dashboard: "Age 26 to 32"."""
    said = phrase(c)
    if said is None:
        return _("%(what)s (not set yet)", what=_(CRITERIA[c.get("key")][0]))
    return said[:1].upper() + said[1:]


def is_set(c) -> bool:
    return phrase(c) is not None


def _city(p):
    return (p.current_city or "").split(",")[0].strip().lower()


def check(c, viewer, cand):
    """Does the candidate meet this criterion? True, False, or None when we cannot tell yet."""
    k = c.get("key")
    if k == "age":
        return None if not cand.age or not c.get("min") else c["min"] <= cand.age <= c.get("max", 99)
    if k == "city":
        mode, same = c.get("mode"), bool(_city(viewer)) and _city(viewer) == _city(cand)
        if mode == "Same city as me":
            return same
        if mode == "My city, or willing to move here":
            return same or (cand.relocation or "").startswith("Open")
        wanted = {x.strip().lower() for x in (c.get("cities") or "").split(",") if x.strip()}
        return _city(cand) in wanted if wanted else None
    if k == "religion":
        if not cand.religion:
            return None
        if cand.religion != c.get("religion"):
            return False
        if c.get("same_community"):
            return None if not (viewer.caste and cand.caste) else viewer.caste.strip().lower() == cand.caste.strip().lower()
        return True
    if k == "education":
        return None if cand.education_degree not in EDU_RANK else EDU_RANK[cand.education_degree] >= EDU_RANK.get(c.get("min"), 1)
    if k == "work":
        return None if not cand.work_field else cand.work_field == c.get("field")
    if k == "income":
        return None if cand.annual_income_lpa is None else cand.annual_income_lpa >= (c.get("min_lpa") or 0)
    if k == "height":
        return None if not cand.height_cm else (c.get("min_cm") or 0) <= cand.height_cm <= (c.get("max_cm") or 999)
    if k == "diet":
        if not cand.diet:
            return None
        return cand.diet in VEG if c.get("diet") in VEG else cand.diet == c.get("diet")
    if k == "habits":
        smoke, drink = cand.smoke == "No", cand.drink == "No"
        if not cand.smoke and not cand.drink:
            return None
        return {"A non-smoker": smoke, "A non-drinker": drink}.get(c.get("rule"), smoke and drink)
    if k == "marital":
        return None if not cand.marital_status else cand.marital_status == c.get("status")
    if k == "language":
        return None if not cand.language else (c.get("language") or "").strip().lower() in cand.language.lower()
    if k == "family":
        return None if not cand.family_type else cand.family_type == c.get("type")
    if k == "kundli":
        if c.get("rule") == "Kundli must match" or not cand.manglik or cand.manglik == "Don't know":
            return None
        return (cand.manglik == "No") if c.get("rule") == "Should not be manglik" else cand.manglik in ("Yes", "Anshik")
    return None


# ---------------------------------------------------------------- where they should live: up to three circles on the map
MAX_REGIONS = 3


def regions(profile) -> list:
    try:
        items = json.loads(profile.pref_regions or "[]")
    except ValueError:
        return []
    return [r for r in items if isinstance(r, dict) and {"lat", "lng", "km"} <= set(r)][:MAX_REGIONS]


def clean_regions(raw: str) -> list:
    """Whatever the map page sent, reduced to at most three sane circles inside India."""
    try:
        items = json.loads(raw or "[]")
    except ValueError:
        return []
    out = []
    for r in items if isinstance(items, list) else []:
        try:
            lat, lng, radius = float(r["lat"]), float(r["lng"]), float(r["km"])
        except (KeyError, TypeError, ValueError):
            continue
        if geo.in_india(lat, lng):
            out.append({"lat": round(lat, 3), "lng": round(lng, 3), "km": int(min(500, max(5, radius)))})
    return out[:MAX_REGIONS]


def in_regions(viewer, cand):
    """True or False when the member drew regions; None when they did not (so anywhere is fine)."""
    circles = regions(viewer)
    if not circles:
        return None
    if cand.lat is None or cand.lng is None:
        return False
    return any(geo.km(r["lat"], r["lng"], cand.lat, cand.lng) <= r["km"] for r in circles)


def describe_region(r) -> str:
    """One circle in plain words: "30 km around Patiala"."""
    city = geo.nearest(r["lat"], r["lng"])
    away = round(geo.km(r["lat"], r["lng"], *geo.SPOT[city.lower()]))
    if away <= 12:
        return _("%(km)s km around %(city)s", km=r["km"], city=city)
    return _("%(km)s km around a spot %(away)s km from %(city)s", km=r["km"], away=away, city=city)
