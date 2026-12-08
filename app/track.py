"""A tiny funnel counter. hit(db, "joined") adds one to today's count for that step.
The Growth page and the growth agent read these; nothing personal is stored."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func

from .models import Event

IST = timezone(timedelta(hours=5, minutes=30))
# in funnel order: (name, what it means)
STEPS = [("visit", "Opened the home page"), ("start", "Started joining"), ("joined", "Finished the six questions"),
         ("prefs", "Said what they want"), ("photo", "Added a photo"), ("open", "Opened their picks"),
         ("answered", "Answered the daily question"), ("interested", "Said interested"), ("mutual", "Mutual interest"),
         ("gate", "Used up their free profiles"), ("upgrade", "Asked for a plan"), ("paid", "Plan paid and started"),
         ("referred", "Joined through a friend's link"), ("service", "Asked for a wedding service"),
         ("service_paid", "Paid for a wedding service")]


def today():
    return datetime.now(IST).date()


def hit(db, name: str):
    """Count one. Never lets a counting problem break the page."""
    try:
        row = db.query(Event).filter(Event.day == today(), Event.name == name).first()
        if row:
            row.count = (row.count or 0) + 1
        else:
            db.add(Event(day=today(), name=name, count=1))
        db.commit()
    except Exception:
        db.rollback()


def total(db, name: str, days: int, offset: int = 0) -> int:
    """Count over `days` days ending `offset` days ago."""
    end = today() - timedelta(days=offset)
    start = end - timedelta(days=days - 1)
    return db.query(func.coalesce(func.sum(Event.count), 0)).filter(Event.name == name, Event.day >= start, Event.day <= end).scalar()


def funnel(db) -> list:
    """[(label, today, last 7 days, the 7 days before, last 30 days)] for every step."""
    return [(label, total(db, name, 1), total(db, name, 7), total(db, name, 7, 7), total(db, name, 30)) for name, label in STEPS]
