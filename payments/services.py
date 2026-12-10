from decimal import Decimal

from django.db import transaction

from .models import Payment


@transaction.atomic
def record_payment(member, amount, method="cash", subscription=None, user=None, remarks="", reference="",
                   kind="payment", notify=True, charge=None):
    amount = Decimal(amount or 0)
    if amount <= 0:
        return None
    if subscription is None and charge is None and kind == "payment":
        subscription = next((s for s in member.subscriptions.exclude(status="cancelled").order_by("start_date")
                             if s.due > 0), None)
        if subscription is None:
            charge = next((c for c in member.charges.filter(is_deleted=False).order_by("date") if c.due > 0), None)
    payment = Payment.objects.create(
        member=member, subscription=subscription, charge=charge, branch=member.branch, amount=amount, method=method,
        received_by=user, remarks=remarks, reference=reference, kind=kind,
    )
    if notify and kind == "payment":
        from notifications.services import notify_member

        transaction.on_commit(lambda: notify_member(member, "payment", amount=amount))
    return payment
