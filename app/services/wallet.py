"""The reseller model, GoHighLevel style.

On top of the revenue share (services/ledger.py), a partner pays a price you set (Prices and limits in
the dashboard) each time they open a profile from the network. The charge comes out of the partner's
prepaid wallet; you record a top-up when they pay you.

The network is everyone who is active: people VOW onboarded and other brokers' clients. When the profile
opened is another broker's client, that broker earns network_owner_share_pct of the price, straight into
their own wallet. They can spend it opening profiles, or you pay it out and record a payout.
"""
import re

from sqlalchemy import func

from .. import i18n
from ..i18n import N_, _
from ..models import Unlock, WalletEntry
from . import rates


KINDS = {"topup": N_("Money added"), "unlock": N_("Profile opened"), "adjust": N_("Correction"), "earn": N_("Earned from another broker"),
         "payout": N_("Earnings paid out")}
# the notes this module and the ledger write beside an entry; they are stored in English and said in the reader's language
NOTES = [(re.compile(r"^Opened profile (?P<code>\S+)$"), N_("Opened profile %(code)s")),
         (re.compile(r"^(?P<who>.+) opened your client (?P<code>\S+)$"), N_("%(who)s opened your client %(code)s")),
         (re.compile(r"^Your share of a sale by (?P<who>.+)$"), N_("Your share of a sale by %(who)s"))]


def say(note) -> str:
    """The note of a wallet entry, as the reader should see it. What a person typed is left as typed."""
    return i18n.stored(note, NOTES)


def earned(db, partner_id: int) -> int:
    """Everything other brokers' activity has put into this wallet so far."""
    return db.query(func.coalesce(func.sum(WalletEntry.amount_inr), 0)).filter(WalletEntry.partner_id == partner_id,
                                                                               WalletEntry.kind == "earn").scalar()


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


def unlock(db, partner, profile, user_id=None, free=False):
    """Charge the partner once for this profile. Opening it again later is free, and so is opening it for a client who
    is on the partner's 6-month or 12-month plan (`free`): VOW has its share of that plan already.
    Raises ValueError with a message for the partner when they cannot afford it."""
    if profile.partner_id == partner.id:
        raise ValueError(_("This is your own client."))
    done = db.query(Unlock).filter(Unlock.partner_id == partner.id, Unlock.profile_id == profile.id).first()
    if done:
        return done
    if free:
        u = Unlock(partner_id=partner.id, profile_id=profile.id, price_inr=0, owner_partner_id=profile.partner_id, owner_share_inr=0)
        db.add(u)
        db.commit()
        return u
    price = rates.get(db, "unlock_price_inr")
    if spendable(db, partner) < price:
        raise ValueError(_("Your wallet is short. Opening a profile costs ₹%(price)s; add money to your wallet first.", price=price))
    owner = profile.partner if profile.partner_id else None
    share = (price * rates.get(db, "network_owner_share_pct") + 50) // 100 if owner else 0
    u = Unlock(partner_id=partner.id, profile_id=profile.id, price_inr=price, owner_partner_id=owner.id if owner else None,
               owner_share_inr=share)
    db.add(u)
    add_entry(db, partner.id, "unlock", -price, f"Opened profile {profile.code}", user_id, profile.id)
    if share:
        add_entry(db, owner.id, "earn", share, f"{partner.brand_name} opened your client {profile.code}", user_id, profile.id)
    return u
