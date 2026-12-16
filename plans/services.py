from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import Subscription


def custom_plan(duration_value, duration_unit):
    """The hidden plan behind a front-desk "custom duration" (e.g. 45 days, 2 months). One per duration."""
    from .models import Plan

    unit = "months" if duration_unit == "months" else "days"
    label = f"{duration_value} {unit if duration_value != 1 else unit.rstrip('s')}"
    plan, _ = Plan.objects.get_or_create(
        is_custom=True, duration_value=duration_value, duration_unit=unit,
        defaults={"name": f"Custom {label}", "price": 0, "is_active": False})
    return plan


@transaction.atomic
def create_subscription(member, plan, start_date=None, discount=0, coupon=None, user=None,
                        charge_admission=None, note="", price=None):
    """Create a subscription. Admission fee is charged only on the member's first plan by default.
    `price` overrides the plan's price (used for custom durations)."""
    start_date = start_date or timezone.localdate()
    price = plan.price if price is None else Decimal(price)
    if charge_admission is None:
        charge_admission = not member.subscriptions.exists()
    discount = Decimal(discount or 0)
    if coupon and coupon.is_valid():
        discount += coupon.discount_for(price)
    else:
        coupon = None
    sub = Subscription(
        member=member, plan=plan, start_date=start_date,
        price=price, admission_fee=plan.get_admission_fee() if charge_admission else 0,
        discount=discount, coupon=coupon, created_by=user, note=note,
    )
    sub.save(recalculate=True)
    apply_holidays_to_subscription(sub)
    member.refresh_status()
    return sub


def renewal_start_date(member):
    """Renewal continues from the current expiry if still active, else starts today."""
    today = timezone.localdate()
    sub = member.current_subscription
    if sub and sub.end_date >= today:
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


# ---------- gym holidays (closed days don't use up a member's plan) ----------
def closed_dates(start, end):
    """Set of dates between start and end (inclusive) on which the gym is closed."""
    from .models import Holiday

    out = set()
    for h in Holiday.objects.filter(start_date__lte=end, end_date__gte=start):
        out |= {d for d in h.dates() if start <= d <= end}
    return out


def extend_past_holidays(end_date, days):
    """New end date after adding `days` open days to end_date (closed days are skipped, not counted)."""
    from .models import Holiday

    closed = set()
    for h in Holiday.objects.filter(end_date__gt=end_date):
        closed |= h.dates()
    d, added = end_date, 0
    while added < days:
        d += timedelta(days=1)
        if d not in closed:
            added += 1
    return d


def _frozen_dates(member, start, end):
    out = set()
    for f in member.freezes.filter(cancelled=False, start_date__lte=end, end_date__gte=start):
        out |= {f.start_date + timedelta(days=i) for i in range(f.days)}
    return out


def _credit(holiday, member, sub, days):
    from .models import HolidayCredit

    old_end = sub.end_date
    sub.end_date = extend_past_holidays(old_end, days)
    sub.save(update_fields=["end_date"])
    return HolidayCredit.objects.create(holiday=holiday, member=member, subscription=sub, days=days,
                                        extended_by=(sub.end_date - old_end).days)


@transaction.atomic
def apply_holiday(holiday):
    """Give every member whose plan covers the closed days those days back. Safe to call twice.
    Days the member was already on hold (frozen) are skipped - the hold already gave them back."""
    from members.models import Member

    member_ids = (Subscription.objects.filter(status="active", start_date__lte=holiday.end_date,
                                              end_date__gte=holiday.start_date)
                  .exclude(member__holiday_credits__holiday=holiday)
                  .values_list("member_id", flat=True).distinct())
    credited = 0
    for member in Member.all_objects.filter(pk__in=list(member_ids)):
        subs = member.subscriptions.filter(status="active", start_date__lte=holiday.end_date,
                                           end_date__gte=holiday.start_date)
        frozen = _frozen_dates(member, holiday.start_date, holiday.end_date)
        covered = {d for d in holiday.dates() for s in subs if s.start_date <= d <= s.end_date} - frozen
        if not covered:
            continue
        sub = member.current_subscription  # the latest plan (a queued renewal moves, not the old one)
        _credit(holiday, member, sub, len(covered))
        member.refresh_status()
        credited += 1
    return credited


@transaction.atomic
def remove_holiday(holiday):
    """Undo the extensions a holiday gave, then delete it."""
    for c in holiday.credits.select_related("subscription", "member"):
        sub = c.subscription
        sub.end_date -= timedelta(days=c.extended_by)
        sub.save(update_fields=["end_date"])
        c.member.refresh_status()
    holiday.delete()


def apply_holidays_to_subscription(sub):
    """A plan bought before/over an already-declared holiday is extended by the closed days inside it
    (days already covered by the member's other plans are not given twice)."""
    from .models import Holiday

    start, end = sub.start_date, sub.end_date  # the plan's own days, before any extension
    others = list(sub.member.subscriptions.filter(status="active").exclude(pk=sub.pk))
    frozen = _frozen_dates(sub.member, start, end)
    for h in Holiday.objects.filter(start_date__lte=end, end_date__gte=start).order_by("start_date"):
        days = {d for d in h.dates() if start <= d <= end} - frozen
        days = {d for d in days if not any(o.start_date <= d <= o.end_date for o in others)}
        if days:
            _credit(h, sub.member, sub, len(days))
