from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import Subscription


@transaction.atomic
def create_subscription(member, plan, start_date=None, discount=0, coupon=None, user=None,
                        charge_admission=None, note=""):
    """Create a subscription. Admission fee is charged only on the member's first plan by default."""
    start_date = start_date or timezone.localdate()
    if charge_admission is None:
        charge_admission = not member.subscriptions.exists()
    discount = Decimal(discount or 0)
    if coupon and coupon.is_valid():
        discount += coupon.discount_for(plan.price)
    else:
        coupon = None
    sub = Subscription(
        member=member, plan=plan, start_date=start_date,
        price=plan.price, admission_fee=plan.get_admission_fee() if charge_admission else 0,
        discount=discount, coupon=coupon, created_by=user, note=note,
    )
    sub.save(recalculate=True)
    member.refresh_status()
    return sub


def renewal_start_date(member):
    """Renewal continues from the current expiry if still active, else starts today."""
    today = timezone.localdate()
    sub = member.current_subscription
    if sub and sub.end_date >= today:
        from datetime import timedelta

        return sub.end_date + timedelta(days=1)
    return today


@transaction.atomic
def change_plan(member, new_plan, user=None):
    """Upgrade / downgrade: unused value of the old plan becomes a discount on the new one."""
    old = member.current_subscription
    credit = Decimal(0)
    if old:
        if old.total_days:
            unused_value = (old.final_amount - old.admission_fee) * old.remaining_days / old.total_days
            credit = min(unused_value, old.paid).quantize(Decimal("0.01"))
            credit = max(credit, Decimal(0))
        old.status = "changed"
        old.end_date = max(old.start_date, timezone.localdate())
        old.save(update_fields=["status", "end_date"])
    new = create_subscription(member, new_plan, timezone.localdate(), discount=min(credit, new_plan.price),
                              user=user, charge_admission=False,
                              note=f"Changed from {old.plan.name}, credit {credit}" if old else "")
    return new, credit
