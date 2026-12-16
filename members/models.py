import re
import uuid
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from gymsettings.validators import nepal_phone, validate_image


def normalize_card(value):
    """Card readers type the number with leading zeros ("0012345678"); store/compare it without them.
    Returns None for anything that isn't a card number a ZKTeco device can hold (1 - 4294967295)."""
    value = re.sub(r"[\s,-]", "", str(value or ""))
    if not value.isdigit() or not 0 < int(value) < 2 ** 32:
        return None
    return str(int(value))


class ActiveMemberManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)


class Member(models.Model):
    GENDERS = [("M", "Male"), ("F", "Female"), ("O", "Other")]
    BLOOD_GROUPS = [(b, b) for b in ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")]
    ACTIVE, EXPIRED, FROZEN, LEFT, PENDING = "active", "expired", "frozen", "left", "pending"
    STATUSES = [
        (ACTIVE, "Active"),
        (EXPIRED, "Expired"),
        (FROZEN, "Frozen"),
        (LEFT, "Left"),
        (PENDING, "No plan yet"),
    ]
    PROVINCES = [
        ("Koshi", "Koshi"), ("Madhesh", "Madhesh"), ("Bagmati", "Bagmati"), ("Gandaki", "Gandaki"),
        ("Lumbini", "Lumbini"), ("Karnali", "Karnali"), ("Sudurpashchim", "Sudurpashchim"),
    ]

    member_id = models.CharField(max_length=20, unique=True, editable=False)
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="members")
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="member_profile")
    full_name = models.CharField(max_length=120)
    gender = models.CharField(max_length=1, choices=GENDERS)
    dob = models.DateField("Date of birth", null=True, blank=True)
    phone = models.CharField(max_length=15, validators=[nepal_phone])
    email = models.EmailField(blank=True)
    province = models.CharField(max_length=20, choices=PROVINCES, blank=True)
    district = models.CharField(max_length=60, blank=True)
    municipality = models.CharField(max_length=80, blank=True)
    ward = models.PositiveSmallIntegerField(null=True, blank=True)
    tole = models.CharField(max_length=80, blank=True)
    id_number = models.CharField("Citizenship / ID no.", max_length=40, blank=True)
    photo = models.ImageField(upload_to="member_photos/", blank=True, validators=[validate_image])
    emergency_name = models.CharField("Emergency contact name", max_length=120, blank=True)
    emergency_phone = models.CharField("Emergency contact phone", max_length=15, blank=True)
    blood_group = models.CharField(max_length=3, choices=BLOOD_GROUPS, blank=True)
    medical_notes = models.TextField(blank=True)
    goal = models.CharField(max_length=120, blank=True, help_text="e.g. Weight loss, Muscle gain")
    custom_fields = models.JSONField(default=dict, blank=True)
    trainer = models.ForeignKey("trainers.Staff", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="pt_members", verbose_name="Personal trainer")
    joined_date = models.DateField(default=date.today)
    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING, db_index=True)
    biometric_id = models.PositiveIntegerField("Biometric device user ID", null=True, blank=True, unique=True,
                                               help_text="User ID on the ZKTeco door device (filled automatically "
                                                         "when a card number is given)")
    card_number = models.CharField("Access card no.", max_length=20, null=True, blank=True, unique=True,
                                   help_text="Number printed on the RFID card / read by the card reader")
    qr_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    notes = models.TextField(blank=True)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = ActiveMemberManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.member_id} - {self.full_name}"

    # ---------- IDs ----------
    def save(self, *args, **kwargs):
        if not self.member_id:
            with transaction.atomic():
                prefix = (self.branch.code if self.branch_id else "GYM").upper()
                last = (Member.all_objects.filter(member_id__startswith=f"{prefix}-")
                        .order_by("-member_id").values_list("member_id", flat=True).first())
                num = int(re.sub(r"\D", "", last.split("-")[-1]) or 0) + 1 if last else 1
                self.member_id = f"{prefix}-{num:04d}"
        if self.card_number and not self.biometric_id:  # a card needs a device user ID; pick the next free one
            from attendance.biometric import next_device_user_id

            self.biometric_id = next_device_user_id()
        super().save(*args, **kwargs)

    # ---------- subscription helpers ----------
    @property
    def current_subscription(self):
        if not hasattr(self, "_current_sub"):
            if hasattr(self, "active_subs"):  # prefetched by list views (avoids one query per row)
                self._current_sub = self.active_subs[0] if self.active_subs else None
            else:
                self._current_sub = (self.subscriptions.filter(status="active")
                                     .select_related("plan").order_by("-end_date").first())
        return self._current_sub

    def fresh_subscription(self):
        """current_subscription re-read from the database (another step may have just moved its end date)."""
        self.__dict__.pop("_current_sub", None)
        self.__dict__.pop("active_subs", None)
        return self.current_subscription

    @property
    def expiry_date(self):
        sub = self.current_subscription
        return sub.end_date if sub else None

    @property
    def days_left(self):
        if not self.expiry_date:
            return None
        return (self.expiry_date - timezone.localdate()).days

    @property
    def total_days(self):
        sub = self.current_subscription
        return (sub.end_date - sub.start_date).days + 1 if sub else 0

    @property
    def active_freeze(self):
        today = timezone.localdate()
        return self.freezes.filter(start_date__lte=today, end_date__gte=today, cancelled=False).first()

    @property
    def total_due(self):
        subs = sum((s.due for s in self.subscriptions.exclude(status="cancelled")), Decimal(0))
        return subs + sum((c.due for c in self.charges.filter(is_deleted=False)), Decimal(0))

    @property
    def age(self):
        if not self.dob:
            return None
        t = timezone.localdate()
        return t.year - self.dob.year - ((t.month, t.day) < (self.dob.month, self.dob.day))

    @property
    def address(self):
        parts = [self.tole, f"Ward {self.ward}" if self.ward else "", self.municipality, self.district, self.province]
        return ", ".join(p for p in parts if p)

    def in_grace_period(self):
        from gymsettings.models import GymSettings

        d = self.days_left
        return d is not None and -GymSettings.load().grace_days <= d < 0

    def can_check_in(self):
        self.refresh_status()
        return self.status == self.ACTIVE or (self.status == self.EXPIRED and self.in_grace_period())

    def refresh_status(self, save=True):
        if hasattr(self, "_current_sub"):
            del self._current_sub
        if hasattr(self, "active_subs"):
            del self.active_subs
        if self.status == self.LEFT:
            return self.status
        if self.active_freeze:
            new = self.FROZEN
        elif self.current_subscription is None:
            new = self.PENDING
        elif self.days_left >= 0 and self.current_subscription.start_date <= timezone.localdate():
            new = self.ACTIVE
        elif self.days_left >= 0:
            new = self.PENDING  # plan starts in the future
        else:
            new = self.EXPIRED
        if new != self.status:
            self.status = new
            if save and self.pk:
                Member.all_objects.filter(pk=self.pk).update(status=new)
                from attendance.biometric import queue_push

                queue_push(self)  # open / shut the door for this member right away
        return new


class BodyMeasurement(models.Model):
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="measurements")
    date = models.DateField(default=date.today)
    weight = models.DecimalField("Weight (kg)", max_digits=5, decimal_places=1)
    height = models.DecimalField("Height (cm)", max_digits=5, decimal_places=1, null=True, blank=True)
    chest = models.DecimalField("Chest (in)", max_digits=5, decimal_places=1, null=True, blank=True)
    waist = models.DecimalField("Waist (in)", max_digits=5, decimal_places=1, null=True, blank=True)
    arms = models.DecimalField("Arms (in)", max_digits=5, decimal_places=1, null=True, blank=True)
    body_fat = models.DecimalField("Body fat %", max_digits=4, decimal_places=1, null=True, blank=True)
    photo = models.ImageField("Progress photo", upload_to="progress/", blank=True, validators=[validate_image])

    class Meta:
        ordering = ["-date"]

    @property
    def bmi(self):
        if not self.height:
            return None
        m = float(self.height) / 100
        return round(float(self.weight) / (m * m), 1)


class Freeze(models.Model):
    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name="freezes")
    start_date = models.DateField(default=date.today)
    end_date = models.DateField()
    reason = models.CharField(max_length=200, blank=True)
    cancelled = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def days(self):
        return (self.end_date - self.start_date).days + 1

    def _open_days(self, start, end):
        """Days in [start, end] that are not gym holidays (holidays are given back separately)."""
        from plans.services import closed_dates

        if end < start:
            return 0
        return (end - start).days + 1 - len(closed_dates(start, end))

    @property
    def credited_days(self):
        return self._open_days(self.start_date, self.end_date)

    def apply(self):
        """Hold: extend the active subscription by the held days (gym-holiday days are not counted twice)."""
        sub = self.member.fresh_subscription()
        if sub:
            sub.end_date += timedelta(days=self.credited_days)
            sub.save(update_fields=["end_date"])
        self.member.refresh_status()

    def unfreeze_now(self):
        """End the freeze early (from today) and give back only the unused days."""
        today = timezone.localdate()
        if today > self.end_date:
            return
        used = max(0, (today - self.start_date).days)  # days frozen before today
        unused = self._open_days(max(today, self.start_date), self.end_date)
        sub = self.member.fresh_subscription()
        if sub and unused > 0:
            sub.end_date -= timedelta(days=unused)
            sub.save(update_fields=["end_date"])
        if used == 0:
            self.cancelled = True
        else:
            self.end_date = today - timedelta(days=1)
        self.save()
        self.member.refresh_status()
