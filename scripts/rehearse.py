"""Rehearse a release: run THIS version against a database made by the version that is live now.

The tests start from an empty SQLite file. Production is Postgres, and its rows were written by older versions, so a
new column is NULL in every one of them. This finds what the tests cannot: a page or a job that breaks on old rows.

    # 1. the live version fills an empty Postgres database through its own tests
    git worktree add /tmp/vow-live origin/main
    (cd /tmp/vow-live && TEST_DATABASE_URL=postgresql://user:pass@127.0.0.1/vow_upgrade UPLOAD_DIR=/tmp/vow-up python -m pytest -q)
    # 2. this version starts on it, opens every page it can reach and runs every job
    DATABASE_URL=postgresql://user:pass@127.0.0.1/vow_upgrade UPLOAD_DIR=/tmp/vow-up python scripts/rehearse.py

It starts the app (which adds the new columns and tables), then opens every page as a visitor, as every member the
old version made, on each matchmaker's own site, and as the owner and each matchmaker signed in, following the links
it finds (GET only). Then it runs every scheduled job once. It lists every server error and leaves with 1 if there is
one. The sign-ins are the ones the tests make. Never point it at the live database: opening a member's page makes
their picks, and a job run sends messages.
"""
import os
import re
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ.update(WEBHOOK_TOKEN="hook-token", SETUP_TOKEN="", SEED_DEMO="", WHATSAPP_PROVIDER="", VOW_ENV="test", JOBS_DISABLED="1")
for key in ("RAILWAY_ENVIRONMENT", "RAILWAY_ENVIRONMENT_NAME", "ANTHROPIC_API_KEY"):
    os.environ.pop(key, None)
if "railway" in os.environ.get("DATABASE_URL", "") or "rlwy" in os.environ.get("DATABASE_URL", ""):
    sys.exit("That looks like the live database. Use a local copy.")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import inspect  # noqa: E402

from app import jobs, models  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402

SIGN_INS = [("me@example.com", "a-long-password", "/admin"), ("sharma@example.com", "partner-password", "/partner"),
            ("gupta@example.com", "another-password", "/partner")]             # made by tests/test_app.py
SKIP = re.compile(r"/logout|/static/|/uploads/|^mailto:|^tel:|^https?://|^#|^javascript:|\.(png|jpg|jpeg|webp|svg|ico|css|js|pdf|csv|xlsx)(\?|$)|/export|/feed", re.I)
bad, total = [], 0


def crawl(client, starts, label, limit=400):
    """Open each start page and every same-site link found on the way."""
    global total
    queue, seen = deque(starts), set()
    while queue and len(seen) < limit:
        path = queue.popleft().split("#")[0]
        if path in seen or SKIP.search(path):
            continue
        seen.add(path)
        try:
            r = client.get(path, follow_redirects=False)
        except Exception as exc:                                    # the app raised instead of answering
            bad.append((label, path, f"{type(exc).__name__}: {str(exc)[:160]}"))
            continue
        if r.status_code >= 500:
            bad.append((label, path, r.status_code))
        elif r.status_code in (301, 302, 303, 307, 308):
            if r.headers.get("location", "").startswith("/"):
                queue.append(r.headers["location"])
        elif "text/html" in r.headers.get("content-type", ""):
            queue.extend(h.replace("&amp;", "&") for h in re.findall(r'href="(/[^"/][^"]*)"', r.text))
    total += len(seen)
    return len(seen)


def main():
    before = {t: {c["name"] for c in inspect(engine).get_columns(t)} for t in inspect(engine).get_table_names()}
    with TestClient(app) as visitor:                                # start-up adds what is missing
        after = {t: {c["name"] for c in inspect(engine).get_columns(t)} for t in inspect(engine).get_table_names()}
        print("health check on the old database:", visitor.get("/healthz").status_code)
        print("tables added:", sorted(set(after) - set(before)) or "none")
        print("columns added:", sorted(f"{t}.{c}" for t in before for c in after[t] - before[t]) or "none")
        print("visitor pages:", crawl(visitor, ["/", "/start", "/signin", "/services", "/privacy", "/partners", "/login", "/api/cities.json",
                                                "/?lang=hi", "/?lang=ur", "/?lang=ta"], "visitor"))
    with SessionLocal() as db:
        members = [(p.id, p.token, p.status) for p in db.query(models.Profile).order_by(models.Profile.id)]
        sites = [p.slug for p in db.query(models.Partner) if p.slug]
    pages = 0
    for pid, token, status in members:
        if token:
            with TestClient(app) as c:                              # each member in a browser of their own
                me = f"/me/{token}"
                pages += crawl(c, [me] + [f"{me}/{p}" for p in ("explore", "map", "you", "invite", "upgrade", "details", "leave", "services")]
                               + [f"{me}?lang=hi", f"{me}/you?lang=ur"] + [f"/start/{k}?edit=1" for k in ("gender", "height_cm", "dob", "about")],
                               f"member {pid} ({status})", limit=120)
    print(f"member pages, {len(members)} members:", pages)
    for slug in sites:
        with TestClient(app) as c:
            print(f"/p/{slug} pages:", crawl(c, [f"/p/{slug}", f"/p/{slug}?lang=hi"], f"site {slug}", limit=80))
    for email, password, home in SIGN_INS:
        with TestClient(app) as c:
            r = c.post("/login", data={"email": email, "password": password}, follow_redirects=False)
            if r.status_code != 303:
                print(f"{email}: no such sign-in in this database, skipped")
                continue
            print(f"{email} dashboard pages:", crawl(c, [home, "/account", home + "?lang=hi"], email, limit=500))
    print("scheduled jobs, each run once:")
    for key, *_ in jobs.JOBS:
        try:
            run = jobs.run_job(key, manual=True)
            print(f"  {key}: {'ok' if run is None or run.ok else 'FAILED'} | {str(getattr(run, 'result', '') or '')[:110]}")
            if run is not None and not run.ok:
                bad.append(("job", key, str(run.result)[:200]))
        except Exception as exc:
            bad.append(("job", key, f"{type(exc).__name__}: {str(exc)[:200]}"))
    print("pages opened in all:", total)
    print("server errors:", len(bad))
    for row in bad:
        print("   ", row)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
