"""SaaS registry: lives only in the main ("registry") database."""
from datetime import date, timedelta

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone


class Tenant(models.Model):
    slug = models.CharField(max_length=40, unique=True, validators=[RegexValidator(r"^[a-z0-9-]+$",
                            "Lowercase letters, numbers and dashes only")], help_text="Subdomain, e.g. powerhouse")
    name = models.CharField("Gym name", max_length=120)
    domain = models.CharField("Custom domain", max_length=120, blank=True, help_text="Optional, e.g. gym.com.np")
    owner_name = models.CharField(max_length=120, blank=True)
    owner_username = models.CharField(max_length=150, blank=True, help_text="Login of the gym owner account")
    owner_phone = models.CharField(max_length=15, blank=True)
    owner_email = models.EmailField(blank=True)
    monthly_fee = models.DecimalField(max_digits=10, decimal_places=2, default=1500)
    paid_until = models.DateField(default=date.today)
    trial_days = models.PositiveSmallIntegerField(default=14)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.slug})"

    @property
    def db_path(self):
        return settings.TENANTS_DIR / f"{self.slug}.sqlite3"

    @property
    def days_left(self):
        return (self.paid_until - timezone.localdate()).days

    @property
    def is_paid(self):
        return self.paid_until >= timezone.localdate()

    def url(self, request=None):
        if self.domain:
            return f"http://{self.domain}/"
        port = ""
        if request is not None and ":" in request.get_host():
            port = ":" + request.get_host().split(":")[1]
        return f"http://{self.slug}.{settings.SAAS_BASE_DOMAIN}{port}/"


class TenantInvoice(models.Model):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="invoices")
    months = models.PositiveSmallIntegerField(default=1)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    method = models.CharField(max_length=20, default="esewa")
    reference = models.CharField(max_length=80, blank=True)
    paid_on = models.DateField(default=date.today)
    period_end = models.DateField()

    class Meta:
        ordering = ["-paid_on"]

    @classmethod
    def record(cls, tenant, months, amount=None, method="cash", reference=""):
        from plans.models import add_months

        start = max(tenant.paid_until, timezone.localdate())
        end = add_months(start, months)
        inv = cls.objects.create(tenant=tenant, months=months, amount=amount if amount is not None else tenant.monthly_fee * months,
                                 method=method, reference=reference, period_end=end)
        tenant.paid_until = end
        tenant.is_active = True
        tenant.save(update_fields=["paid_until", "is_active"])
        return inv


def trial_end(days):
    return timezone.localdate() + timedelta(days=days)
