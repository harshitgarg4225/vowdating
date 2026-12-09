"""Small builders for dashboard pages. Every dashboard screen is tiles + forms + tables,
rendered by templates/dash.html, so a new screen is a few lines of Python."""
from . import prefs
from .choices import F  # noqa: F401  (re-exported for the route modules)
from .i18n import N_, _
from .ui import render, templates

# What a status is called. It is stored and compared as written here; ui.badge says it in the reader's language.
STATUS = [N_("new"), N_("active"), N_("paused"), N_("pending"), N_("unverified"), N_("verified"), N_("rejected"), N_("approved"),
          N_("declined"), N_("connected"), N_("paid"), N_("cancelled"), N_("settled"), N_("due"), N_("suspended"), N_("deleted"),
          N_("demo"), N_("confirmed"), N_("dropped")]


# The profile's questions were written for the person answering them ("I am a", "Do you own a home?"). On the dashboard a
# matchmaker or the team fills them in and reads them for somebody else, so there the same fields are worded about "them".
# Keyed by what app/choices.py stores; the value is shown through the `t` filter like any other label.
THEIRS = {
    "About you": N_("About them"), "Professional details": N_("Their work"), "More about me / my family": N_("More about them and their family"),
    "I am a": N_("Woman or man"), "Looking for": N_("Who they are looking for"), "Current city": N_("City they live in now"),
    "Hometown": N_("Where they are from"), "Designation": N_("Their job title"),
    "Type your city": N_("Type their city"), "Time to settle": N_("When they want to marry"),
    "Staying after marriage?": N_("Where they will live after marriage"), "Open to meet": N_("When they can meet"),
    "Shown on the map instead of your job title.": N_("Shown on the map instead of their job title."), "Company": N_("Where they work"),
    "Own home?": N_("Owns a home"), "Own car?": N_("Owns a car"), "Family home city": N_("City their family lives in"),
    "Living with parents?": N_("Lives with parents"), "Kundli matters?": N_("Kundli matters to them"), "Manglik?": N_("Manglik"),
    "In your own words": N_("In their own words"),
    "What your days look like, what your family is like, what you want next.":
        N_("What their days look like, what their family is like, what they want next."),
}


def theirs(x):
    """A field of the profile, a section's name or a label as the dashboard words it: about them, not about you."""
    if isinstance(x, dict):
        return {**x, **{k: THEIRS.get(x[k], x[k]) for k in ("label", "placeholder", "help") if x.get(k)}}
    return THEIRS.get(x, x)


def tall(cm):
    """A height the way people say it, with the centimetres we store: "5 ft 3 in (160 cm)"."""
    try:
        return _("%(feet)s (%(cm)s cm)", feet=prefs.feet(float(cm)), cm=round(float(cm)))
    except (TypeError, ValueError):
        return cm


templates.env.filters.update(theirs=theirs, tall=tall)


def table(title, columns, rows, empty="Nothing here yet."):
    return dict(title=title, columns=columns, rows=rows, empty=empty)


def row(cells, actions=()):
    return dict(cells=cells, actions=list(actions))


def act(label, url, tone="", **fields):
    """A one-click POST button in a table row."""
    return dict(label=label, url=url, tone=tone, fields=fields)


def form(title, action, fields, submit="Save", values=None, intro="", aside=""):
    """`aside` is ready-made markup shown above the fields: a code to scan, say."""
    return dict(title=title, action=action, fields=fields, submit=submit, values=values or {}, intro=intro, aside=aside)


def page(request, user, title, **kw):
    return render(request, "dash.html", user=user, title=title, **kw)


def as_int(raw, lo=None, hi=None):
    try:
        n = int(str(raw).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    if (lo is not None and n < lo) or (hi is not None and n > hi):
        return None
    return n
