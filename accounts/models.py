from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    OWNER = "owner"
    MANAGER = "manager"
    RECEPTIONIST = "receptionist"
    TRAINER = "trainer"
    ACCOUNTANT = "accountant"
    MEMBER = "member"
    ROLES = [
        (OWNER, "Super Admin (Owner)"),
        (MANAGER, "Branch Manager"),
        (RECEPTIONIST, "Receptionist"),
        (TRAINER, "Trainer"),
        (ACCOUNTANT, "Accountant"),
        (MEMBER, "Member"),
    ]
    STAFF_ROLES = (OWNER, MANAGER, RECEPTIONIST, TRAINER, ACCOUNTANT)

    role = models.CharField(max_length=20, choices=ROLES, default=RECEPTIONIST)
    phone = models.CharField(max_length=15, blank=True, db_index=True)
    branch = models.ForeignKey("branches.Branch", null=True, blank=True, on_delete=models.SET_NULL)
    must_change_password = models.BooleanField(default=False, help_text="Set when the platform admin generated "
                                               "the password; the user must choose their own on next login.")

    def has_role(self, *roles):
        if self.is_superuser or self.role == self.OWNER:
            return True
        return self.role in roles

    @property
    def is_member(self):
        return self.role == self.MEMBER and not self.is_superuser

    @property
    def is_gym_staff(self):
        return self.is_superuser or self.role in self.STAFF_ROLES


class ActivityLog(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=20)  # created / updated / deleted / login ...
    model = models.CharField(max_length=60, blank=True)
    object_repr = models.CharField(max_length=200, blank=True)
    detail = models.TextField(blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]

    def __str__(self):
        return f"{self.user} {self.action} {self.object_repr}"


class LoginAttempt(models.Model):
    """Tiny built-in rate limiter (keeps us free of extra packages)."""

    identifier = models.CharField(max_length=150, db_index=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)
