"""Small builders for dashboard pages. Every dashboard screen is tiles + forms + tables,
rendered by templates/dash.html, so a new screen is a few lines of Python."""
from .choices import F  # noqa: F401  (re-exported for the route modules)
from .ui import render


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
