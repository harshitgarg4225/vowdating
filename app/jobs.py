"""Background engines and the scheduler that runs them.

The web app starts one small loop (see main.py). Every few minutes it checks, in India time,
which engines are due today and have not run yet, and runs them. A row in job_runs with a
unique (job, day) is the lock, so an engine runs once a day even after a restart or with
two copies of the app. Each engine can also be run from the dashboard (Engines) or by hand.
"""
import asyncio
import logging
from datetime import datetime, time, timedelta, timezone

from sqlalchemy.exc import IntegrityError

from .config import settings
from .db import SessionLocal
from .models import IntroRequest, JobRun, now

log = logging.getLogger("vow.jobs")
IST = timezone(timedelta(hours=5, minutes=30))


def _picks(db):
    from agents import recommender
    return recommender.run(db)


def _income(db):
    from agents import income_verifier
    return income_verifier.precheck(db)


def _intros(db):
    from .services import whatsapp
    cutoff = now() - timedelta(days=2)
    stuck = db.query(IntroRequest).filter(IntroRequest.status.in_(("new", "approved")), IntroRequest.created_at < cutoff).count()
    if stuck:
        whatsapp.ops_alert(db, f"{stuck} introductions have waited over two days. Open Intro requests.")
    return f"{stuck} introductions waiting over two days"


def _summary(db):
    """Yesterday in one line: kept here, printed to the server log, and sent to the owner's WhatsApp when that is on."""
    from . import summary, track
    from .services import whatsapp
    line = summary.digest(db, track.today() - timedelta(days=1))
    print("VOW-DAILY " + line, flush=True)
    whatsapp.ops_alert(db, line)
    return line


def _growth(db):
    from agents import growth
    return growth.run(db)


def _upkeep(name):
    def run(db):
        from agents import upkeep
        return getattr(upkeep, name)(db)
    return run


# key, name, time of day (IST), what it does, function
JOBS = [
    ("growth_agent", "Growth engine", time(8, 0), "A script: finds the step of the funnel that leaks most and proposes one "
     "untried experiment for it a week. Never repeats one. Ask Claude for a second idea on the Growth page.", _growth),
    ("daily_summary", "Daily summary", time(8, 30), "Adds up yesterday in one line: new profiles, who matched whom (by "
     "code), money and what is waiting for you. The full page is Daily summary.", _summary),
    ("daily_picks", "Daily picks", time(9, 0), f"Tells each member who has someone new to see, with their link. The "
     f"{settings.picks_per_day} picks are chosen the moment they open it. People who have stopped opening hear less often.", _picks),
    ("income_precheck", "Income pre-check", time(10, 0), "Reads new income proofs and writes a summary, so your review takes "
     "seconds: a script for typed PDFs, Claude only for scans and photos. It never approves anything.", _income),
    ("photo_check", "Photo check", time(10, 30), "Optional, needs the AI key. Every photo is already measured by a script the "
     "moment it is uploaded (blurry, dark, a screenshot). This asks Claude the one thing a script cannot see: is it one adult?",
     _upkeep("photos")),
    ("nudges", "Finish-your-profile nudges", time(18, 30), "Reminds people, at most every three days, to add photos, "
     "preferences or income proof.", _upkeep("nudges")),
    ("wallet_alerts", "Partner wallet alerts", time(11, 0), "Warns partners whose wallet cannot cover two more profiles.",
     _upkeep("wallets")),
    ("intro_followup", "Intro follow-up", time(12, 0), "Tells you when an introduction has waited more than two days, so "
     "nobody is left hanging.", _intros),
    ("freshness", "Freshness sweep", time(3, 0), "Pauses profiles that have not opened their picks in 45 days and asks "
     "if they are still looking.", _upkeep("freshness")),
]
BY_KEY = {j[0]: j for j in JOBS}
MESSAGES_PEOPLE = {"daily_summary", "daily_picks", "nudges", "wallet_alerts"}
LATE_MINUTES = 6 * 60


def run_job(key: str, manual: bool = False) -> JobRun | None:
    """Run one engine now. Returns its run row, or None if today's scheduled run already happened."""
    stamp = datetime.now(IST)
    day = stamp.strftime("%Y-%m-%d") + (stamp.strftime(" %H:%M:%S manual") if manual else "")
    with SessionLocal() as db:
        run = JobRun(job=key, day=day)
        db.add(run)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return None
        try:
            run.result = str(BY_KEY[key][4](db))[:2000]
        except Exception as exc:
            db.rollback()
            run = db.get(JobRun, run.id)
            run.ok, run.result = False, f"{type(exc).__name__}: {exc}"[:2000]
            log.exception("job %s failed", key)
        run.finished_at = now()
        db.commit()
        return run


def due(db, stamp=None) -> list:
    """The engines to run now. One that messages people is never started hours late: if the app was down at its
    time, today's run is recorded as skipped, so nobody gets a "your picks are ready" in the middle of the night."""
    stamp = stamp or datetime.now(IST)
    day = stamp.strftime("%Y-%m-%d")
    ran = {j for (j,) in db.query(JobRun.job).filter(JobRun.day == day)}
    todo = []
    for key, _, at, _, _ in JOBS:
        if stamp.time() < at or key in ran:
            continue
        late = (stamp.hour * 60 + stamp.minute) - (at.hour * 60 + at.minute)
        if key in MESSAGES_PEOPLE and late > LATE_MINUTES:
            db.add(JobRun(job=key, day=day, ok=True, finished_at=now(), result="skipped today: the app was not running at its time"))
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
            continue
        todo.append(key)
    return todo


async def scheduler():
    await asyncio.sleep(45)
    while True:
        try:
            with SessionLocal() as db:
                todo = due(db)
            for key in todo:
                await asyncio.to_thread(run_job, key)
        except Exception:
            log.exception("scheduler pass failed")
        await asyncio.sleep(300)
