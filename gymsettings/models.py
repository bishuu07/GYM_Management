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

    # Public website design (each gym's site looks different)
    LAYOUTS = [
        ("classic", "Classic"),
        ("minimal", "Minimal"),
        ("split", "Split"),
        ("showcase", "Showcase"),
    ]
    PALETTES = {  # name: (label, primary, secondary, accent)
        "blaze": ("Blaze (default)", "#ff3c00", "#00e5ff", "#c6ff00"),
        "ocean": ("Ocean", "#0077ff", "#00c2a8", "#ffd60a"),
        "forest": ("Forest", "#2e9e44", "#a3d65c", "#f2c14e"),
        "royal": ("Royal", "#7b2ff7", "#f107a3", "#ffd23f"),
        "sunset": ("Sunset", "#ff6b35", "#f7c59f", "#efefd0"),
        "crimson": ("Crimson", "#d90429", "#8d99ae", "#edf2f4"),
        "gold": ("Black & gold", "#d4a017", "#f5e6b3", "#ffffff"),
        "mono": ("Monochrome", "#222222", "#777777", "#bbbbbb"),
    }
    FONTS = {  # name: (label, CSS family, Google Fonts family or "")
        "bebas": ("Bebas Neue - bold, condensed", '"Bebas Neue", Impact, sans-serif', ""),
        "oswald": ("Oswald - strong, sporty", '"Oswald", Impact, sans-serif', "Oswald:wght@500;700"),
        "montserrat": ("Montserrat - modern, clean", '"Montserrat", system-ui, sans-serif', "Montserrat:wght@600;800"),
        "playfair": ("Playfair Display - elegant", '"Playfair Display", Georgia, serif', "Playfair+Display:wght@600;800"),
        "anton": ("Anton - heavy, impact", '"Anton", Impact, sans-serif', "Anton"),
        "system": ("System font - fastest", 'system-ui, -apple-system, "Segoe UI", sans-serif', ""),
    }
    SECTIONS = [  # key, label - the public home page shows the enabled ones in this order
        ("about", "About & facilities"), ("plans", "Membership plans"), ("classes", "Class timetable"),
        ("trainers", "Trainers"), ("gallery", "Gallery"), ("testimonials", "Testimonials"),
        ("bmi", "BMI calculator"), ("join", "Join / contact form"),
    ]
    DEFAULT_SECTIONS = "about,plans,classes,trainers,gallery,testimonials,bmi,join"

    site_layout = models.CharField("Website layout", max_length=12, choices=LAYOUTS, default="classic")
    site_palette = models.CharField("Colour preset", max_length=12, default="blaze",
                                    choices=[(k, v[0]) for k, v in PALETTES.items()] + [("custom", "Custom colours")])
    site_font = models.CharField("Heading font", max_length=12, default="bebas",
                                 choices=[(k, v[0]) for k, v in FONTS.items()])
    site_mode = models.CharField("Website colour mode", max_length=5, default="dark",
                                 choices=[("dark", "Dark"), ("light", "Light")])
    hero_headline = models.CharField("Hero headline", max_length=60, default="Train Hard.", blank=True,
                                     help_text="Big line under the gym name on the home page")
    site_sections = models.CharField(max_length=200, default=DEFAULT_SECTIONS)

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

    @property
    def section_list(self):
        """Enabled public-site sections, in the owner's order."""
        valid = {k for k, _ in self.SECTIONS}
        return [s for s in (self.site_sections or "").split(",") if s in valid]

    @property
    def font_family(self):
        return self.FONTS.get(self.site_font, self.FONTS["bebas"])[1]

    @property
    def font_url(self):
        g = self.FONTS.get(self.site_font, self.FONTS["bebas"])[2]
        return f"https://fonts.googleapis.com/css2?family={g}&display=swap" if g else ""

    def apply_palette(self):
        if self.site_palette in self.PALETTES:
            _, self.primary_color, self.secondary_color, self.accent_color = self.PALETTES[self.site_palette]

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
