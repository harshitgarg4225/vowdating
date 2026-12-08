"""The reseller model, GoHighLevel style.

A partner buys from VOW at a fixed cost and resells at any price. The one thing VOW charges for
today is opening a profile that VOW onboarded: PROFILE_UNLOCK_INR (50) each. Charges come out of
the partner's wallet; you record a top-up when they pay you. What they charge their own clients
is their business and stays 100% theirs.
"""
from sqlalchemy import func

from ..config import settings
from ..models import Unlock, WalletEntry


def balance(db, partner_id: int) -> int:
    return db.query(func.coalesce(func.sum(WalletEntry.amount_inr), 0)).filter(WalletEntry.partner_id == partner_id).scalar()


def spendable(db, partner) -> int:
    return balance(db, partner.id) + (partner.credit_limit_inr or 0)


def add_entry(db, partner_id, kind, amount_inr, note="", user_id=None, profile_id=None):
    e = WalletEntry(partner_id=partner_id, kind=kind, amount_inr=amount_inr, note=note[:200], created_by=user_id,
                    profile_id=profile_id)
    db.add(e)
    db.commit()
    return e


def unlocked_ids(db, partner_id: int) -> set:
    return {pid for (pid,) in db.query(Unlock.profile_id).filter(Unlock.partner_id == partner_id)}


def unlock(db, partner, profile, user_id=None):
    """Charge the partner once for this profile. Opening it again later is free.
    Raises ValueError with a message for the partner when they cannot afford it."""
    if profile.partner_id is not None:
        raise ValueError("Only profiles onboarded by VOW can be opened.")
    done = db.query(Unlock).filter(Unlock.partner_id == partner.id, Unlock.profile_id == profile.id).first()
    if done:
        return done
    price = settings.unlock_price_inr
    if spendable(db, partner) < price:
        raise ValueError(f"Your wallet is short. Opening a profile costs ₹{price}; add money to your wallet first.")
    u = Unlock(partner_id=partner.id, profile_id=profile.id, price_inr=price)
    db.add(u)
    add_entry(db, partner.id, "unlock", -price, f"Opened profile {profile.code}", user_id, profile.id)
    return u
