"""The profile, asked one question at a time.

ESSENTIAL is the handful of answers we need before a profile exists. MORE is everything else
from the biodata, each on its own screen and each skippable, offered after the person has
already seen their first picks. Order here is the order people see.
"""
from .choices import PROFILE_FIELDS, F

FIELD = {f["name"]: f for f in PROFILE_FIELDS}
HEIGHTS = [(str(round((ft * 12 + inch) * 2.54)), f"{ft} ft {inch} in  ({round((ft * 12 + inch) * 2.54)} cm)")
           for ft in (4, 5, 6) for inch in range(12) if 4 * 12 + 6 <= ft * 12 + inch <= 6 * 12 + 8]


def Step(key, title, names=None, help="", choice=False, optional=True, when=None, fields=None):
    return dict(key=key, title=title, help=help, choice=choice, optional=optional, when=when,
                fields=fields or [FIELD[n] for n in (names or [key])])


ESSENTIAL = [
    Step("gender", "I am a", choice=True, optional=False, help="Six quick answers and you see your first picks."),
    Step("looking_for", "I am looking for", choice=True, optional=False),
    Step("full_name", "What is your name?", optional=False,
         help="Only our team sees it. The people you are shown to never see your name."),
    Step("whatsapp", "What is your WhatsApp number?", optional=False,
         help="Your picks and introductions arrive here. We never show it to anyone."),
    Step("dob", "When were you born?", optional=False, help="People see your age, never your birthday."),
    Step("current_city", "Which city do you live in?", optional=False),
]

_kundli = lambda p: p.kundli_matters == "Yes"  # noqa: E731
MORE = [
    Step("religion", "What is your religion?", choice=True),
    Step("caste", "Your community, if it matters to you", help="Leave it out if it does not."),
    Step("height_cm", "How tall are you?", fields=[F("height_cm", "Height", "select", options=HEIGHTS, cast=int)]),
    Step("diet", "What do you eat?", choice=True),
    Step("smoke", "Do you smoke?", choice=True),
    Step("drink", "Do you drink?", choice=True),
    Step("marital_status", "Your marital status", choice=True),
    Step("education_degree", "How far did you study?", choice=True),
    Step("work_field", "What field do you work in?", choice=True),
    Step("job", "What do you do, and where?", ["designation", "company"]),
    Step("annual_income_lpa", "What do you earn in a year?", help="In lakh rupees. Add proof later to earn the verified mark."),
    Step("time_to_settle", "How soon do you want to settle down?", choice=True),
    Step("relocation", "Would you move cities?", choice=True),
    Step("staying_after_marriage", "After marriage, where would you live?", choice=True),
    Step("family_type", "What is your family like?", choice=True),
    Step("living_with_parents", "Do you live with your parents?", choice=True),
    Step("parents", "What do your parents do?", ["father_occupation", "mother_occupation"]),
    Step("siblings", "Brothers and sisters", ["brothers", "sisters"]),
    Step("language", "Which languages do you speak at home?"),
    Step("home", "Where is home?", ["hometown", "family_home_city"]),
    Step("kundli_matters", "Does kundli matter to you?", choice=True),
    Step("manglik", "Are you manglik?", choice=True, when=_kundli),
    Step("birth", "Birth time and place, for kundli matching", ["birth_time", "birth_place"], when=_kundli),
    Step("assets", "Home and car", ["own_home", "own_car"]),
    Step("college", "Where did you study?"),
    Step("about", "Anything else, in your own words?", help="A few lines about you and your family."),
]
STEPS = {s["key"]: s for s in ESSENTIAL + MORE}


def answered(profile, step) -> bool:
    return any(getattr(profile, f["name"]) not in (None, "") for f in step["fields"])


def applies(profile, step) -> bool:
    return step["when"] is None or step["when"](profile)


def next_more(profile, skipped=()):
    """The next optional question this person has not answered or skipped, or None."""
    for s in MORE:
        if applies(profile, s) and not answered(profile, s) and s["key"] not in skipped:
            return s
    return None


def completeness(profile) -> int:
    """0-100: how much of the profile is there. Drives the nudge on the member page."""
    steps = [s for s in MORE if applies(profile, s)]
    facts = sum(answered(profile, s) for s in steps) / max(1, len(steps))
    has_prefs = bool((profile.pref_criteria or "").strip("[] ") or profile.pref_unique)
    proof = profile.income_status in ("pending", "verified")
    return round(facts * 55 + min(len(profile.photos), 4) / 4 * 25 + has_prefs * 12 + proof * 8)


SHOWN = ["height_cm", "religion", "caste", "marital_status", "diet", "smoke", "drink", "education_degree", "college",
         "work_field", "designation", "company", "annual_income_lpa", "time_to_settle", "relocation",
         "staying_after_marriage", "family_type", "living_with_parents", "father_occupation", "mother_occupation",
         "brothers", "sisters", "language", "hometown", "kundli_matters", "manglik", "own_home", "own_car"]


def public_facts(profile) -> list:
    """What another member may read about this person: everything useful, never the name,
    the number, the email, the birth details or the exact place."""
    out = []
    for name in SHOWN:
        v = getattr(profile, name)
        if v in (None, ""):
            continue
        if name == "height_cm":
            inches = round(v / 2.54)
            v = f"{inches // 12} ft {inches % 12} in"
        elif name == "annual_income_lpa":
            v = f"{v:g} LPA" + (" (verified)" if profile.income_status == "verified" else "")
        out.append((FIELD[name]["label"].replace(" (cm)", "").replace(" (LPA)", "").rstrip("?"), v))
    return out
