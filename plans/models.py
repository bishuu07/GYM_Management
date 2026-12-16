import calendar
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum
from django.utils import timezone


def add_months(d, months):
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


class Plan(models.Model):
    CATEGORIES = [(c, c) for c in ("Gym", "Cardio", "Gym + Cardio", "Yoga", "Zumba", "CrossFit",
                                    "Martial Arts", "Swimming", "Personal Training", "Other")]
    SHIFTS = [("any", "Any time"), ("morning", "Morning"), ("day", "Day"), ("evening", "Evening")]
    GENDERS = [("all", "Everyone"), ("F", "Ladies only"), ("M", "Gents only")]
    UNITS = [("days", "Days"), ("months", "Months")]
    TYPES = [("single", "Single"), ("couple", "Couple"), ("family", "Family"), ("student", "Student")]

    name = models.CharField(max_length=80)
    category = models.CharField(max_length=30, choices=CATEGORIES, default="Gym")
    plan_type = models.CharField(max_length=10, choices=TYPES, default="single")
    duration_value = models.PositiveIntegerField(default=1)
    duration_unit = models.CharField(max_length=6, choices=UNITS, default="months")
    price = models.DecimalField(max_digits=10, decimal_places=2)
    admission_fee = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True,
                                        help_text="Leave empty to use the gym's default admission fee")
    includes_pt = models.BooleanField("Includes personal training", default=False)
    shift = models.CharField(max_length=10, choices=SHIFTS, default="any")
    gender = models.CharField(max_length=3, choices=GENDERS, default="all")
    description = models.TextField(blank=True, help_text="One feature per line (shown on pricing cards)")
    color = models.CharField(max_length=9, default="#ff3c00")
    is_featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    # Made on the fly for a "custom duration" (e.g. 45 days) at the front desk. Never offered as a plan;
    # the price is set on each subscription.
    is_custom = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["price"]

    def __str__(self):
        return f"{self.name} ({self.duration_label})"

    @property
    def duration_label(self):
        unit = self.duration_unit if self.duration_value != 1 else self.duration_unit.rstrip("s")
        return f"{self.duration_value} {unit}"

    def end_date_for(self, start):
        if self.duration_unit == "months":
            return add_months(start, self.duration_value) - timedelta(days=1)
        return start + timedelta(days=self.duration_value - 1)

    def features(self):
        return [line.strip() for line in self.description.splitlines() if line.strip()]

    def get_admission_fee(self):
        if self.admission_fee is not None:
            return self.admission_fee
        from gymsettings.models import GymSettings

        return GymSettings.load().admission_fee


class Coupon(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=80, help_text="e.g. Dashain Offer, Student Discount")
    discount_type = models.CharField(max_length=7, choices=[("percent", "Percent %"), ("flat", "Flat amount")])
    value = models.DecimalField(max_digits=10, decimal_places=2)
    valid_from = models.DateField(default=date.today)
    valid_to = models.DateField()
    max_uses = models.PositiveIntegerField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.code} - {self.name}"

    @property
    def used_count(self):
        return self.subscriptions.count()

    def is_valid(self):
        today = timezone.localdate()
        if not self.is_active or not (self.valid_from <= today <= self.valid_to):
            return False
        return self.max_uses is None or self.used_count < self.max_uses

    def discount_for(self, amount):
        if self.discount_type == "percent":
            return (Decimal(amount) * self.value / 100).quantize(Decimal("0.01"))
        return min(Decimal(amount), self.value)


class Subscription(models.Model):
    STATUSES = [("active", "Active"), ("changed", "Changed plan"), ("cancelled", "Cancelled")]

    member = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="subscriptions")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")
    start_date = models.DateField(default=date.today)
    end_date = models.DateField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    admission_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    coupon = models.ForeignKey(Coupon, null=True, blank=True, on_delete=models.SET_NULL, related_name="subscriptions")
    vat_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    final_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    status = models.CharField(max_length=10, choices=STATUSES, default="active")
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date", "-id"]

    def __str__(self):
        return f"{self.member.full_name} - {self.plan.name}"

    def calculate(self):
        from gymsettings.models import GymSettings

        gym = GymSettings.load()
        if not self.end_date:
            self.end_date = self.plan.end_date_for(self.start_date)
        subtotal = max(Decimal(0), Decimal(self.price) + Decimal(self.admission_fee) - Decimal(self.discount))
        self.vat_amount = (subtotal * gym.vat_percent / 100).quantize(Decimal("0.01")) if gym.vat_enabled else 0
        self.final_amount = subtotal + self.vat_amount

    def save(self, *args, **kwargs):
        recalculate = kwargs.pop("recalculate", False)
        if recalculate or self.final_amount in (None, 0) or not self.end_date:
            self.calculate()
        super().save(*args, **kwargs)

    @property
    def paid(self):
        total = self.payments.filter(is_deleted=False).aggregate(
            s=Sum("amount", filter=models.Q(kind="payment")),
            r=Sum("amount", filter=models.Q(kind="refund")),
        )
        return (total["s"] or Decimal(0)) - (total["r"] or Decimal(0))

    @property
    def due(self):
        if self.status == "cancelled":
            return Decimal(0)
        return max(Decimal(0), self.final_amount - self.paid)

    @property
    def total_days(self):
        return (self.end_date - self.start_date).days + 1

    @property
    def remaining_days(self):
        today = timezone.localdate()
        if today > self.end_date:
            return 0
        return (self.end_date - max(today, self.start_date)).days + 1


class Holiday(models.Model):
    """Days the gym is closed (Dashain, Tihar, ...). Members don't lose these days: their plans are pushed back."""
    name = models.CharField(max_length=80, help_text="e.g. Dashain, Tihar, Gym renovation")
    start_date = models.DateField()
    end_date = models.DateField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date"]

    def __str__(self):
        return f"{self.name} ({self.start_date} - {self.end_date})"

    @property
    def days(self):
        return (self.end_date - self.start_date).days + 1

    def dates(self):
        return {self.start_date + timedelta(days=i) for i in range(self.days)}


class HolidayCredit(models.Model):
    """How many days one member got back for one holiday (kept so deleting the holiday can undo it)."""
    holiday = models.ForeignKey(Holiday, on_delete=models.CASCADE, related_name="credits")
    member = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="holiday_credits")
    subscription = models.ForeignKey(Subscription, on_delete=models.CASCADE, related_name="holiday_credits")
    days = models.PositiveIntegerField(help_text="Closed days that fell inside the member's plan")
    extended_by = models.PositiveIntegerField(help_text="How far the expiry moved (skips other closed days)")
    created_at = models.DateTimeField(auto_now_add=True)
