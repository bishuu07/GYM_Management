from datetime import date

from django.conf import settings
from django.db import models, transaction

from gymsettings import nepal


class Payment(models.Model):
    METHODS = [
        ("cash", "Cash"), ("esewa", "eSewa"), ("khalti", "Khalti"), ("fonepay", "Fonepay QR"),
        ("bank", "Bank transfer"), ("imepay", "IME Pay"), ("card", "Card"),
    ]
    KINDS = [("payment", "Payment"), ("refund", "Refund")]

    invoice_no = models.CharField(max_length=30, unique=True, editable=False)
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="payments")
    subscription = models.ForeignKey("plans.Subscription", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="payments")
    charge = models.ForeignKey("payments.Charge", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="payments")
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="payments")
    kind = models.CharField(max_length=8, choices=KINDS, default="payment")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    method = models.CharField(max_length=10, choices=METHODS, default="cash")
    date = models.DateField(default=date.today, db_index=True)
    reference = models.CharField("Transaction ref.", max_length=80, blank=True)
    remarks = models.CharField(max_length=200, blank=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.invoice_no} - {self.amount}"

    def save(self, *args, **kwargs):
        if not self.invoice_no:
            from gymsettings.models import GymSettings

            prefix = GymSettings.load().invoice_prefix or "INV"
            bs = nepal.to_bs(self.date)
            year = bs.year if bs else self.date.year
            if self.kind == "refund":
                prefix += "-R"
            stem = f"{prefix}-{year}-"
            with transaction.atomic():
                last = (Payment.objects.filter(invoice_no__startswith=stem)
                        .order_by("-invoice_no").values_list("invoice_no", flat=True).first())
                num = int(last.rsplit("-", 1)[-1]) + 1 if last else 1
                self.invoice_no = f"{stem}{num:04d}"
        super().save(*args, **kwargs)

    @property
    def signed_amount(self):
        return -self.amount if self.kind == "refund" else self.amount


class Charge(models.Model):
    """Anything a member owes besides plan fees: shop items, locker fee, class fee, fines..."""

    KINDS = [("product", "Shop / product"), ("locker", "Locker fee"), ("class", "Class fee"), ("other", "Other")]
    member = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="charges")
    kind = models.CharField(max_length=10, choices=KINDS, default="other")
    description = models.CharField(max_length=200)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    date = models.DateField(default=date.today)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.description} ({self.amount})"

    @property
    def paid(self):
        from decimal import Decimal

        from django.db.models import Q, Sum

        t = self.payments.filter(is_deleted=False).aggregate(
            s=Sum("amount", filter=Q(kind="payment")), r=Sum("amount", filter=Q(kind="refund")))
        return (t["s"] or Decimal(0)) - (t["r"] or Decimal(0))

    @property
    def due(self):
        from decimal import Decimal

        if self.is_deleted:
            return Decimal(0)
        return max(Decimal(0), self.amount - self.paid)


class OnlinePayment(models.Model):
    """Tracks an eSewa / Khalti checkout until it is verified."""

    GATEWAYS = [("esewa", "eSewa"), ("khalti", "Khalti")]
    uuid = models.CharField(max_length=60, unique=True)
    gateway = models.CharField(max_length=10, choices=GATEWAYS)
    subscription = models.ForeignKey("plans.Subscription", on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=12, default="initiated")
    gateway_ref = models.CharField(max_length=120, blank=True)
    payment = models.OneToOneField(Payment, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
