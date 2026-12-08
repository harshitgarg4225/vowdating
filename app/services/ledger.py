"""The revenue split. VOW keeps PLATFORM_SHARE_PCT (40) of what a partner sells; the partner keeps the rest.
A sale VOW makes directly has no partner, so VOW keeps all of it."""
from ..config import settings
from ..models import Payment


def split(amount_inr: int, platform_pct: int, has_partner: bool = True):
    """-> (platform_share, partner_share) in whole rupees; the two always add up to the amount."""
    if amount_inr < 0:
        raise ValueError("amount cannot be negative")
    if not has_partner:
        return amount_inr, 0
    platform = (amount_inr * platform_pct + 50) // 100
    return platform, amount_inr - platform


def record_payment(db, *, partner_id, profile_id, plan_kind, amount_inr, method="", reference="", note="", user_id=None):
    pct = settings.platform_share_pct if partner_id else 100
    platform, partner = split(amount_inr, settings.platform_share_pct, has_partner=bool(partner_id))
    p = Payment(partner_id=partner_id, profile_id=profile_id, plan_kind=plan_kind, amount_inr=amount_inr,
                share_pct=pct, platform_share_inr=platform, partner_share_inr=partner,
                method=method, reference=reference[:80], note=note[:200], recorded_by=user_id,
                settled=not partner_id)
    db.add(p)
    db.commit()
    return p
