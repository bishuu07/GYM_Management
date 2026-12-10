from django.db import models
from django.utils import timezone


class Attendance(models.Model):
    METHODS = [("manual", "Reception search"), ("qr", "QR scan"), ("portal", "Member portal"), ("bio", "Biometric")]

    member = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="attendance")
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT)
    date = models.DateField(default=timezone.localdate, db_index=True)
    check_in = models.DateTimeField(default=timezone.now)
    check_out = models.DateTimeField(null=True, blank=True)
    method = models.CharField(max_length=10, choices=METHODS, default="manual")

    class Meta:
        ordering = ["-check_in"]

    def __str__(self):
        return f"{self.member} {self.date}"

    @property
    def duration_minutes(self):
        if not self.check_out:
            return None
        return int((self.check_out - self.check_in).total_seconds() // 60)


class BiometricDevice(models.Model):
    """ZKTeco (or compatible) fingerprint / face attendance machine on the gym LAN."""
    name = models.CharField(max_length=60, default="Front door")
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT)
    ip = models.GenericIPAddressField("IP address")
    port = models.PositiveIntegerField(default=4370)
    password = models.PositiveIntegerField(default=0, help_text="Device comm key (usually 0)")
    is_active = models.BooleanField(default=True)
    last_sync = models.DateTimeField(null=True, blank=True)
    last_result = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return f"{self.name} ({self.ip})"
