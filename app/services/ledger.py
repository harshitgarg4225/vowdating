"""Sales, recorded by hand (UPI, cash), and how each one is shared.

A partner's sale is split: VOW's share (platform_share_pct, 40 by default) and the partner's (the
rest). The split is fixed when the sale is recorded and stays due until you mark it received.
A sale VOW makes itself has no partner, so all of it is VOW's.

Opening VOW profiles is charged separately, on top, from the partner's wallet (services/wallet.py).
"""
from ..models import Payment
from . import rates


def split(amount_inr: int, platform_pct: int, has_partner: bool = True):
    """-> (VOW's share, partner's share) in whole rupees; the two always add up to the amount."""
    if amount_inr < 0:
        raise ValueError("amount cannot be negative")
    if not has_partner:
        return amount_inr, 0
    platform = (amount_inr * platform_pct + 50) // 100
    return platform, amount_inr - platform


def record_sale(db, *, partner_id, profile_id, plan_kind, amount_inr, method="", reference="", note="", user_id=None):
    if amount_inr <= 0:
        raise ValueError("amount must be positive")
    pct = rates.get(db, "platform_share_pct") if partner_id else 100
    vow, partner = split(amount_inr, pct, has_partner=bool(partner_id))
    p = Payment(partner_id=partner_id, profile_id=profile_id, plan_kind=plan_kind, amount_inr=amount_inr, share_pct=pct,
                platform_share_inr=vow, partner_share_inr=partner, method=method, reference=reference[:80], note=note[:200],
                recorded_by=user_id, settled=not partner_id)
    db.add(p)
    db.commit()
    return p
