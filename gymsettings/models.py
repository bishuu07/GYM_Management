from django.core.cache import cache
from django.db import models

from .validators import validate_image


class GymSettings(models.Model):
    """Single-row table holding everything that makes the system fit ANY gym."""

    DATE_MODES = [("BS", "Bikram Sambat (BS)"), ("AD", "Gregorian (AD)"), ("BOTH", "Both BS & AD")]

    # Identity
    name = models.CharField(max_length=120, default="My Gym")
    tagline = models.CharField(max_length=200, default="Train Hard. Stay Strong.")
    about = models.TextField(blank=True)
    logo = models.ImageField(upload_to="logos/", blank=True, validators=[validate_image])
    favicon = models.ImageField(upload_to="logos/", blank=True, validators=[validate_image])
    hero_image = models.ImageField(upload_to="logos/", blank=True, validators=[validate_image])
    payment_qr = models.ImageField("Fonepay / eSewa QR", upload_to="logos/", blank=True, validators=[validate_image])
    address = models.CharField(max_length=255, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    pan_vat_no = models.CharField("PAN / VAT no.", max_length=30, blank=True)
    map_embed_url = models.URLField(blank=True, max_length=600)
    facebook = models.URLField(blank=True)
    instagram = models.URLField(blank=True)

    # Branding
    primary_color = models.CharField(max_length=9, default="#ff3c00")
    secondary_color = models.CharField(max_length=9, default="#00e5ff")
    accent_color = models.CharField(max_length=9, default="#c6ff00")

    # Localisation
    currency_symbol = models.CharField(max_length=8, default="Rs.")
    date_mode = models.CharField(max_length=4, choices=DATE_MODES, default="BOTH")
    default_language = models.CharField(max_length=5, choices=[("en", "English"), ("ne", "Nepali")], default="en")
    opening_hours = models.CharField(max_length=120, default="5:00 AM - 9:00 PM")
    weekly_holiday = models.CharField(max_length=40, default="Saturday")

    # Billing rules
    invoice_prefix = models.CharField(max_length=10, default="GYM")
    vat_enabled = models.BooleanField(default=False)
    vat_percent = models.DecimalField(max_digits=5, decimal_places=2, default=13)
    admission_fee = models.DecimalField(max_digits=10, decimal_places=2, default=1000)
    grace_days = models.PositiveIntegerField(default=3)
    freeze_allowed = models.BooleanField(default=True)
    max_freeze_days = models.PositiveIntegerField(default=30)

    # Feature switches
    feature_trainers = models.BooleanField("Trainers & staff", default=True)
    feature_expenses = models.BooleanField("Expenses & profit", default=True)
    feature_sms = models.BooleanField("SMS notifications", default=False)
    feature_online_payment = models.BooleanField("Online payment (eSewa / Khalti)", default=True)
    feature_multi_branch = models.BooleanField("Multi-branch", default=False)
    feature_qr_attendance = models.BooleanField("QR attendance", default=True)
    feature_website = models.BooleanField("Public website", default=True)
    feature_body_tracking = models.BooleanField("Body measurements", default=True)
    feature_workouts = models.BooleanField("Workout plans", default=True)
    feature_diet = models.BooleanField("Diet plans", default=True)
    feature_classes = models.BooleanField("Group classes & booking", default=True)
    feature_inventory = models.BooleanField("Equipment inventory", default=True)
    feature_shop = models.BooleanField("Shop / product sales", default=True)
    feature_lockers = models.BooleanField("Lockers", default=True)
    feature_challenges = models.BooleanField("Leaderboard & challenges", default=True)
    feature_whatsapp = models.BooleanField("WhatsApp / Viber buttons", default=True)

    setup_complete = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "Gym settings"

    def __str__(self):
        return self.name

    @classmethod
    def cache_key(cls):
        # one cache entry per database, so SaaS tenants never see each other's settings
        from django.db import connections

        return f"gym_settings:{connections['default'].settings_dict['NAME']}"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        cache.delete(self.cache_key())

    @classmethod
    def load(cls):
        obj = cache.get(cls.cache_key())
        if obj is None:
            obj, _ = cls.objects.get_or_create(pk=1)
            cache.set(cls.cache_key(), obj, 300)
        return obj
