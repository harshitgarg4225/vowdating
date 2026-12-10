"""The numbers you set yourself, from the dashboard (Prices and limits):

  platform_share_pct   VOW's share of what a partner collects from clients (the partner keeps the rest)
  unlock_price_inr     what a partner pays VOW, on top, to open one profile VOW onboarded
  free_scroll          profiles a member is shown for free, in all (daily picks, scroll and map together): details, no photos
  scroll_per_referral  more profiles for each friend who joins through them
  pack_size            profiles a member buys at a time ("the next 5"); the price for each is the seller's "Per profile" price
  network_owner_share_pct  of the opening price, what goes to the broker whose client was opened
  broker_split_pct     of the partner's share of a sale shared between two brokers, what goes to the other broker
  biodata_per_day      biodata files a partner may upload in a day
  ai_daily_inr         the most the AI agents may spend in a day (agents/llm.py); 0 switches them off

and three pieces of text: upi_id and upi_name, where members pay VOW for a plan, and contact_whatsapp, the number
matchmakers and members message when they need a person at VOW (kept as 9198..., shown only where a page says
"message VOW"; CONTACT_WHATSAPP gives it a starting value).

Environment variables give the starting values; a value saved in the dashboard wins.
"""
from ..config import settings
from ..models import Setting

LIMITS = {"platform_share_pct": (0, 100), "unlock_price_inr": (0, 100000), "free_scroll": (0, 1000), "scroll_per_referral": (0, 1000),
          "pack_size": (1, 100), "network_owner_share_pct": (0, 100), "broker_split_pct": (0, 100), "biodata_per_day": (0, 500),
          "ai_daily_inr": (0, 100000)}


def get(db, key: str) -> int:
    row = db.get(Setting, key)
    try:
        return int(row.value) if row else int(getattr(settings, key))
    except ValueError:
        return int(getattr(settings, key))


TEXT = {"upi_id": 80, "upi_name": 60, "contact_whatsapp": 20}          # key -> longest value kept


def text(db, key: str) -> str:
    row = db.get(Setting, key)
    return row.value if row else str(getattr(settings, key, "") or "")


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
