"""Sales, recorded by hand (UPI, cash), and how each one is shared.

A partner's sale is split: VOW's share (platform_share_pct, 40 by default) and the partner's (the
rest). The split is fixed when the sale is recorded and stays due until you mark it received.
A sale VOW makes itself has no partner, so all of it is VOW's.

Opening network profiles is charged separately, on top, from the partner's wallet (services/wallet.py).

A sale can be shared with another broker, when their client was the other side of the match. The other
broker's part (broker_split_pct, 50 by default) comes out of the selling partner's share, never out of
VOW's. The seller pays it to VOW along with VOW's share, and when you mark the sale received, VOW credits
it to the other broker's wallet. Neither broker has to chase the other.
"""
from ..models import Payment
from . import rates, wallet


def split(amount_inr: int, platform_pct: int, has_partner: bool = True):
    """-> (VOW's share, partner's share) in whole rupees; the two always add up to the amount."""
    if amount_inr < 0:
        raise ValueError("amount cannot be negative")
    if not has_partner:
        return amount_inr, 0
    platform = (amount_inr * platform_pct + 50) // 100
    return platform, amount_inr - platform


def record_sale(db, *, partner_id, profile_id, plan_kind, amount_inr, method="", reference="", note="", user_id=None,
                co_partner_id=None):
    if amount_inr <= 0:
        raise ValueError("amount must be positive")
    pct = rates.get(db, "platform_share_pct") if partner_id else 100
    vow, partner = split(amount_inr, pct, has_partner=bool(partner_id))
    co = (partner * rates.get(db, "broker_split_pct") + 50) // 100 if partner_id and co_partner_id else 0
    p = Payment(partner_id=partner_id, profile_id=profile_id, plan_kind=plan_kind, amount_inr=amount_inr, share_pct=pct,
                platform_share_inr=vow, partner_share_inr=partner - co, co_partner_id=co_partner_id if co else None,
                co_share_inr=co, method=method, reference=reference[:80], note=note[:200], recorded_by=user_id,
                settled=not partner_id)
    db.add(p)
    db.commit()
    return p


def owed(payment) -> int:
    """What the selling partner owes VOW for this sale: VOW's share, plus the other broker's part that VOW passes on."""
    return payment.platform_share_inr + (payment.co_share_inr or 0)


def settle(db, payment, user_id=None):
    """You have received what the partner owed on this sale. The other broker's part, if any, goes into their wallet."""
    if payment.settled or not payment.partner_id:
        return False
    payment.settled = True
    db.commit()
    if payment.co_partner_id and payment.co_share_inr:
        wallet.add_entry(db, payment.co_partner_id, "earn", payment.co_share_inr,
                         f"Your share of a sale by {payment.partner.brand_name}", user_id, payment.profile_id)
    return True
