"""The numbers you set yourself, from the dashboard (Prices and limits):

  platform_share_pct   VOW's share of what a partner collects from clients (the partner keeps the rest)
  unlock_price_inr     what a partner pays VOW, on top, to open one profile VOW onboarded
  free_scroll          profiles a member is shown for free, in all (daily picks, scroll and map together)
  scroll_per_referral  more profiles for each friend who joins through them

and two pieces of text: upi_id and upi_name, where members pay VOW for a plan.

Environment variables give the starting values; a value saved in the dashboard wins.
"""
from ..config import settings
from ..models import Setting

LIMITS = {"platform_share_pct": (0, 100), "unlock_price_inr": (0, 100000), "free_scroll": (0, 1000), "scroll_per_referral": (0, 1000)}


def get(db, key: str) -> int:
    row = db.get(Setting, key)
    try:
        return int(row.value) if row else int(getattr(settings, key))
    except ValueError:
        return int(getattr(settings, key))


TEXT = {"upi_id": 80, "upi_name": 60}          # key -> longest value kept


def text(db, key: str) -> str:
    row = db.get(Setting, key)
    return row.value if row else ""


def put_text(db, key: str, value: str):
    value = (value or "").strip()[:TEXT[key]]
    row = db.get(Setting, key)
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))
    db.commit()


def put(db, key: str, value: int):
    lo, hi = LIMITS[key]
    if not lo <= value <= hi:
        raise ValueError(f"{key} must be between {lo} and {hi}")
    row = db.get(Setting, key)
    if row:
        row.value = str(value)
    else:
        db.add(Setting(key=key, value=str(value)))
    db.commit()
