"""Translations: find every sentence the product shows, and check each language against that list.

    python scripts/i18n.py sync            rebuild app/locales/messages.json, the list of sentences and where each is used
    python scripts/i18n.py check           per language: how much is translated, and any translation that would break a page
    python scripts/i18n.py todo hi [part]  the sentences a language still lacks (part: journey, member, partner, owner)

Where sentences come from:
  templates      {{ _("...") }}, {% trans %}...{% endtrans %}
  Python         _("..."), _n(one, many, n), N_("..."); the text given to flash(); errors[...] = "..." and error = "...";
                 and the words given as title=, note=, help= and the like
  data           the questions, options and service descriptions in the modules listed in DATA below, which are stored
                 in English and translated where they are shown (the `t` filter)

A sentence belongs to one part of the product, the most public place it is used: journey (joining and the daily pages),
member (everything else a member can reach), partner (a matchmaker's site and dashboard), owner (VOW's own dashboard,
which stays in English).
"""
import ast
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LOCALES = ROOT / "app" / "locales"
LIST = LOCALES / "messages.json"
PARTS = ["journey", "member", "partner", "owner"]

JOURNEY_T = {"base.html", "_lang.html", "_fields.html", "_card.html", "landing.html", "join.html", "wiz_step.html", "wiz_prefs.html",
             "wiz_photos.html", "wiz_proof.html", "wiz_regions.html", "me.html", "match.html", "explore.html", "member_map.html",
             "you.html", "invite.html", "upgrade.html", "signin.html", "message.html", "details.html", "leave.html", "_services.html"}
PARTNER_T = {"partners.html", "forgot.html", "dash.html", "_table.html", "dash_base.html", "dash_profile.html", "dash_client_new.html", "account.html",
             "login.html", "reset.html", "_profile_form.html"}
OWNER_T = {"setup.html", "summary.html"}
JOURNEY_PY = {"app/onboarding.py", "app/prefs.py", "app/why.py", "app/routes/onboard.py", "app/routes/member.py", "app/routes/own.py",
              "app/membership.py", "app/text.py", "app/ui.py", "app/i18n.py"}
PARTNER_PY = {"app/routes/partner.py", "app/routes/biodata.py", "app/dash.py", "app/tenancy.py", "app/services/wallet.py",
              "app/services/ledger.py", "agents/biodata.py", "app/visible.py"}
# functions only the owner reaches, in a file other people use too
OWNER_FUNCS = {"app/routes/auth.py": {"setup_page", "setup", "forgot_page", "forgot"}}
# functions in the owner's dashboard that the matchmaker's dashboard uses too: their sentences are the partner's
SHARED = {"app/routes/admin.py": {"edit_page", "edit_save", "plan_fields", "save_plans", "request_rows", "decide_request", "read_sale",
                                  "start_from_sale", "split_rows"},
          "app/routes/public.py": {"create_profile"}}
OWNER_PY = {"app/routes/admin.py", "app/routes/reports.py", "app/summary.py", "app/jobs.py", "app/track.py", "app/memory.py", "app/seed.py",
            "app/config.py", "app/db.py", "app/main.py", "app/services/rates.py", "app/services/erase.py", "app/services/sheets.py"}
# module -> the names whose text is stored in English and shown through the `t` filter
DATA = {
    "app/choices.py": None,                       # None: every name in capitals
    "app/onboarding.py": None,
    "app/prefs.py": ["CRITERIA"],
    "app/daily.py": ["QUESTIONS"],
    "app/vas.py": ["ABOUT", "ASK", "EVENT", "WHEN", "WORDS", "STAGES", "OPEN"],
    "app/membership.py": None,
    "app/routes/own.py": ["REASONS"],
    "app/routes/services.py": None,
    "app/routes/partner.py": None,
    "app/routes/biodata.py": None,
    "app/visible.py": ["CHOICES", "EXPLAIN"],
}
SKIP_NAMES = {"TOP_CITIES", "CITIES", "ALIASES", "PALETTES", "EDU_RANK", "RANGES", "VEG", "SERVICE_VENDOR", "VENDOR_SERVICE", "FIELD",
              "SHOWN", "ESSENTIAL", "MORE", "ESSENTIAL_KEYS", "PACKS", "KEYS"}
SKIP_KEYS = {"name", "type", "ui", "format", "key", "show_when", "suggest", "when", "start", "top", "pair", "lo", "hi", "kind", "tone",
             "url", "action", "icon", "status", "autocomplete", "inputmode", "pattern", "accept"}
SAY_KW = {"error", "title", "note", "help", "label", "lede", "hint", "empty", "intro", "submit", "placeholder", "line", "blurb", "more",
          "lo_label", "hi_label", "unit", "noun", "quick_suffix", "say", "head", "sub", "button", "cta", "summary_title", "legend"}
PROSE = re.compile(r"[A-Za-z]{2}")
IDENT = re.compile(r"^[a-z0-9_./:#-]+$")


def part_of_template(name):
    if name in OWNER_T:
        return "owner"
    if name in PARTNER_T or name.startswith("partner_"):
        return "partner"
    return "journey" if name in JOURNEY_T else "member"


def part_of_python(rel):
    if rel in PARTNER_PY:
        return "partner"
    if rel in OWNER_PY or rel.startswith("agents/"):
        return "owner" if rel != "agents/replies.py" else "member"
    if rel in PARTNER_PY:
        return "partner"
    return "journey" if rel in JOURNEY_PY or rel in {"app/choices.py", "app/daily.py"} else "member"


def is_prose(s, loose=False):
    if not isinstance(s, str) or not PROSE.search(s) or IDENT.match(s) or len(s) > 600:
        return False
    return loose or bool(re.match(r"[A-Z<(₹0-9]", s) or " " in s.strip())


class Found:
    def __init__(self):
        self.items = {}          # text -> {"part": .., "fmt": bool, "at": [..]}

    def add(self, text, part, fmt, at):
        text = text if fmt else text
        if not text or not PROSE.search(text):
            return
        it = self.items.setdefault(text, {"part": part, "fmt": fmt, "at": []})
        if PARTS.index(part) < PARTS.index(it["part"]):
            it["part"] = part
        it["fmt"] = it["fmt"] or fmt
        if at not in it["at"] and len(it["at"]) < 4:
            it["at"].append(at)


def from_templates(found):
    from app.ui import templates
    env = templates.env
    for f in sorted((ROOT / "app" / "templates").glob("*.html")):
        part, source = part_of_template(f.name), f.read_text(encoding="utf-8")
        owner, inside = set(), False                 # lines between {# owner #} and {# /owner #}: only the owner sees them
        for n, text in enumerate(source.split("\n"), 1):
            inside = (inside or "{# owner #}" in text) and "{# /owner #}" not in text
            if inside:
                owner.add(n)
        for line, func, msg in env.extract_translations(source):
            for one in (msg if isinstance(msg, tuple) else (msg,)):
                if isinstance(one, str):
                    found.add(one, "owner" if line in owner else part, True, f"{f.name}:{line}")


def consts(node, loose=False):
    """Every sentence inside a literal, leaving out dictionary keys and the values of keys that are settings."""
    if isinstance(node, ast.Constant):
        if is_prose(node.value, loose):
            yield node.value
    elif isinstance(node, ast.Dict):
        for k, v in zip(node.keys, node.values):
            key = k.value if isinstance(k, ast.Constant) else None
            if key in SKIP_KEYS:
                continue
            yield from consts(v, loose or key in SAY_KW or key == "options")
    elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        for e in node.elts:
            yield from consts(e, loose)
    elif isinstance(node, ast.Call):
        for a in node.args:
            yield from consts(a, loose)
        for kw in node.keywords:
            if kw.arg not in SKIP_KEYS:
                yield from consts(kw.value, loose or kw.arg in SAY_KW or kw.arg == "options")
    elif isinstance(node, ast.IfExp):
        yield from consts(node.body, loose)
        yield from consts(node.orelse, loose)
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        yield from consts(node.left, loose)
        yield from consts(node.right, loose)
    elif isinstance(node, ast.DictComp) or isinstance(node, ast.ListComp):
        return


def call_name(node):
    f = node.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def from_python(found):
    files = sorted((ROOT / "app").rglob("*.py")) + sorted((ROOT / "agents").glob("*.py"))
    for f in files:
        rel = f.relative_to(ROOT).as_posix()
        tree = ast.parse(f.read_text(encoding="utf-8"))
        shared = {id(n) for fn in tree.body if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name in SHARED.get(rel, ())
                  for n in ast.walk(fn)}
        owners = {id(n) for fn in tree.body if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name in OWNER_FUNCS.get(rel, ())
                  for n in ast.walk(fn)}
        for node in ast.walk(tree):
            part = "partner" if id(node) in shared else "owner" if id(node) in owners else part_of_python(rel)
            at = f"{rel}:{getattr(node, 'lineno', 0)}"
            if isinstance(node, ast.Call):
                name = call_name(node)
                if name in {"_", "_n", "N_", "gettext", "ngettext"}:
                    for a in node.args[:2 if name in {"_n", "ngettext"} else 1]:
                        if isinstance(a, ast.Constant) and isinstance(a.value, str):
                            found.add(a.value, part, name != "N_", at)
                    continue
                if name in {"flash", "back"} and len(node.args) > 1:          # back(request, path, "what to tell them")
                    for arg in node.args[1:3]:
                        for s in consts(arg, loose=True):
                            found.add(s, part, False, at)
                for kw in node.keywords:
                    if kw.arg in SAY_KW:
                        for s in consts(kw.value, loose=True):
                            found.add(s, part, False, at)
                if name in {"table", "form", "act", "page", "row", "F", "tile", "step", "Step", "message", "badge"}:
                    for a in node.args:
                        for s in consts(a):
                            found.add(s, part, False, at)
            elif isinstance(node, ast.Assign) and len(node.targets) == 1:
                t = node.targets[0]
                named = t.id if isinstance(t, ast.Name) else t.value.id if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) else ""
                if named in {"error", "errors", "wrong", "problem"}:
                    for s in consts(node.value, loose=True):
                        found.add(s, part, False, at)
        if rel in DATA:
            wanted = DATA[rel]
            for node in tree.body:
                if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    name = node.targets[0].id
                    if name.isupper() and name not in SKIP_NAMES and (wanted is None or name in wanted):
                        for s in consts(node.value):
                            found.add(s, part, False, f"{rel}:{node.lineno}")


def from_scripts(found):
    from app import i18n
    for f in sorted((ROOT / "app" / "static" / "js").glob("*.js")):
        for w in i18n.script_words(f.read_text(encoding="utf-8")):
            found.add(w, "journey", False, f"js/{f.name}")


def extract():
    found = Found()
    from_templates(found)
    from_python(found)
    from_scripts(found)
    return found.items


def placeholders(text):
    return sorted(re.findall(r"%\((\w+)\)s", text))


def tags(text):
    return sorted(re.findall(r"</?[a-zA-Z][^>]*>", text))


def problems(key, value, fmt):
    out = []
    if fmt:
        if placeholders(key) != placeholders(value):
            out.append("values differ")
        if "%" in re.sub(r"%%|%\(\w+\)s", "", value):
            out.append("a lone % sign")
        if tags(key) != tags(value):
            out.append("tags differ")
    return out


def load_list():
    return json.loads(LIST.read_text(encoding="utf-8")) if LIST.exists() else {}


def sync():
    items = extract()
    order = sorted(items, key=lambda k: (PARTS.index(items[k]["part"]), items[k]["at"][0].split(":")[0], k))
    LIST.write_text(json.dumps({k: items[k] for k in order}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    counts = {p: sum(1 for v in items.values() if v["part"] == p) for p in PARTS}
    words = {p: sum(len(k.split()) for k, v in items.items() if v["part"] == p) for p in PARTS}
    print("sentences:", counts, "words:", words)


def check(verbose=True):
    from app import i18n
    items = load_list()
    bad = 0
    for code, own, english in i18n.LANGUAGES:
        if code == "en":
            continue
        raw = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8") or "{}")
        cover = []
        for p in PARTS:
            keys = [k for k, v in items.items() if v["part"] == p]
            cover.append(f"{p} {sum(1 for k in keys if raw.get(k))}/{len(keys)}")
        wrong = [(k, problems(k, v, items[k]["fmt"])) for k, v in raw.items() if k in items and v]
        wrong = [(k, w) for k, w in wrong if w]
        stale = [k for k in raw if k not in items]
        bad += len(wrong)
        if verbose:
            print(f"{code} {english:10} " + "  ".join(cover) + (f"  no longer used: {len(stale)}" if stale else ""))
            for k, w in wrong[:20]:
                print("   wrong:", ", ".join(w), "::", k[:90])
    return bad


def todo(code, part=None):
    items = load_list()
    have = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8") or "{}")
    for i, (k, v) in enumerate(items.items()):
        if not have.get(k) and (part is None or v["part"] == part):
            print(f"{i}\t{k}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "sync":
        sync()
    elif cmd == "todo":
        todo(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    else:
        sys.exit(1 if check() else 0)
