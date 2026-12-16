from django.db import models
from django.utils import timezone


class Attendance(models.Model):
    METHODS = [("manual", "Reception search"), ("qr", "QR scan"), ("portal", "Member portal"),
               ("card", "Access card (kiosk)"), ("bio", "Door device (finger / card)")]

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


class EnrollJob(models.Model):
    """One remote fingerprint enrolment: the system tells the door device to show its "place finger" screen
    for a member / staff, the person presses the finger 3 times, the device reports back."""
    FINGERS = [(6, "Right index"), (7, "Right middle"), (5, "Right thumb"), (3, "Left index"), (2, "Left middle"),
               (4, "Left thumb"), (8, "Right ring"), (1, "Left ring"), (9, "Right little"), (0, "Left little")]
    STARTING, WAITING, DONE, FAILED = "starting", "waiting", "done", "failed"
    STATUSES = [(STARTING, "Connecting"), (WAITING, "Waiting for finger"), (DONE, "Registered"), (FAILED, "Failed")]

    device = models.ForeignKey(BiometricDevice, on_delete=models.CASCADE)
    member = models.ForeignKey("members.Member", null=True, blank=True, on_delete=models.CASCADE)
    staff = models.ForeignKey("trainers.Staff", null=True, blank=True, on_delete=models.CASCADE)
    finger = models.PositiveSmallIntegerField(choices=FINGERS, default=6)
    status = models.CharField(max_length=10, choices=STATUSES, default=STARTING)
    message = models.CharField(max_length=250, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def person(self):
        return self.member or self.staff

    @property
    def is_stale(self):
        """Server restarted mid-enrolment, or the device never answered."""
        from datetime import timedelta

        return self.status in (self.STARTING, self.WAITING) and timezone.now() - self.created_at > timedelta(minutes=5)


class DeviceTemplate(models.Model):
    """Backup of a fingerprint taken from the door device. Blocked people (expired, frozen, left) are removed
    from the device, because ZKTeco firmware has no reliable "disabled" flag; when they renew they are put back
    with these templates, so nobody has to enrol again."""
    user_id = models.PositiveIntegerField("Device user ID", db_index=True)
    fid = models.PositiveSmallIntegerField("Finger")
    valid = models.PositiveSmallIntegerField(default=1)
    template = models.BinaryField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("user_id", "fid")]
