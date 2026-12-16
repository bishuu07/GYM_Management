from datetime import date

from django.db import models
from django.utils import timezone

from gymsettings.validators import validate_image


class Staff(models.Model):
    ROLES = [("trainer", "Trainer"), ("receptionist", "Receptionist"), ("manager", "Manager"),
             ("cleaner", "Cleaner"), ("accountant", "Accountant"), ("other", "Other")]
    SHIFTS = [("morning", "Morning"), ("day", "Day"), ("evening", "Evening"), ("full", "Full day")]

    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="staff")
    user = models.OneToOneField("accounts.User", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="staff_profile")
    name = models.CharField(max_length=120)
    photo = models.ImageField(upload_to="staff/", blank=True, validators=[validate_image])
    phone = models.CharField(max_length=15)
    email = models.EmailField(blank=True)
    role = models.CharField(max_length=15, choices=ROLES, default="trainer")
    specialization = models.CharField(max_length=150, blank=True, help_text="e.g. Strength, Yoga, CrossFit")
    certificates = models.TextField(blank=True)
    bio = models.TextField(blank=True)
    salary = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    pt_commission_percent = models.DecimalField("PT commission %", max_digits=5, decimal_places=2, default=0)
    shift = models.CharField(max_length=10, choices=SHIFTS, default="full")
    join_date = models.DateField(default=date.today)
    show_on_website = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    biometric_id = models.PositiveIntegerField("Biometric device user ID", null=True, blank=True, unique=True,
                                               help_text="User ID on the ZKTeco door device (staff use 9001 and up; "
                                                         "filled automatically by Send to door device)")

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "staff"

    def __str__(self):
        return self.name


class SalaryPayment(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="salaries")
    month_label = models.CharField("Month (BS)", max_length=20, help_text="e.g. 2082 Mangsir")
    basic = models.DecimalField(max_digits=10, decimal_places=2)
    commission = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    bonus = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    advance_deduction = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    paid_on = models.DateField(default=date.today)
    remarks = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-paid_on"]

    @property
    def net(self):
        return self.basic + self.commission + self.bonus - self.advance_deduction


class StaffAttendance(models.Model):
    staff = models.ForeignKey(Staff, on_delete=models.CASCADE, related_name="attendance")
    date = models.DateField(default=timezone.localdate)
    check_in = models.DateTimeField(default=timezone.now)
    check_out = models.DateTimeField(null=True, blank=True)
    method = models.CharField(max_length=10, choices=[("manual", "Reception"), ("bio", "Door device")],
                              default="manual")

    class Meta:
        ordering = ["-check_in"]
