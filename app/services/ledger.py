"""Sales people record by hand (UPI, cash). VOW's own sales and each partner's sales are kept apart:
a partner's sale is entirely theirs. What partners owe VOW is in their wallet (services/wallet.py)."""
from ..models import Payment


def record_sale(db, *, partner_id, profile_id, plan_kind, amount_inr, method="", reference="", note="", user_id=None):
    if amount_inr <= 0:
        raise ValueError("amount must be positive")
    p = Payment(partner_id=partner_id, profile_id=profile_id, plan_kind=plan_kind, amount_inr=amount_inr, share_pct=0,
                platform_share_inr=0 if partner_id else amount_inr, partner_share_inr=amount_inr if partner_id else 0,
                method=method, reference=reference[:80], note=note[:200], recorded_by=user_id, settled=True)
    db.add(p)
    db.commit()
    return p
