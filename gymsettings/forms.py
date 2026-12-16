from django import forms
from django.contrib.auth.forms import UserCreationForm

from accounts.models import User
from branches.models import Branch
from plans.models import Plan

from .models import GymSettings

COLOR = forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"})


class GymInfoForm(forms.ModelForm):
    class Meta:
        model = GymSettings
        fields = ["name", "tagline", "address", "phone", "email", "pan_vat_no", "opening_hours", "weekly_holiday"]


class BrandingForm(forms.ModelForm):
    class Meta:
        model = GymSettings
        fields = ["logo", "primary_color", "secondary_color", "accent_color", "date_mode", "default_language",
                  "currency_symbol"]
        widgets = {"primary_color": COLOR, "secondary_color": COLOR, "accent_color": COLOR}


class FirstBranchForm(forms.ModelForm):
    class Meta:
        model = Branch
        fields = ["name", "code", "address", "phone"]


class FirstPlanForm(forms.ModelForm):
    class Meta:
        model = Plan
        fields = ["name", "category", "duration_value", "duration_unit", "price"]


class OwnerForm(UserCreationForm):
    class Meta:
        model = User
        fields = ["username", "first_name", "email", "phone"]


class SettingsForm(forms.ModelForm):
    class Meta:
        model = GymSettings
        # the public-website look has its own page (Website design)
        exclude = ["setup_complete", "site_layout", "site_palette", "site_font", "site_mode", "hero_headline",
                   "site_sections"]
        widgets = {
            "primary_color": COLOR, "secondary_color": COLOR, "accent_color": COLOR,
            "about": forms.Textarea(attrs={"rows": 3}),
        }

    SECTIONS = [
        ("Gym identity", ["name", "tagline", "about", "address", "phone", "email", "pan_vat_no",
                          "opening_hours", "weekly_holiday", "map_embed_url", "facebook", "instagram"]),
        ("Branding", ["logo", "favicon", "hero_image", "payment_qr", "primary_color", "secondary_color",
                      "accent_color"]),
        ("Localisation", ["currency_symbol", "date_mode", "default_language"]),
        ("Billing & membership rules", ["invoice_prefix", "vat_enabled", "vat_percent", "admission_fee",
                                        "grace_days", "freeze_allowed", "max_freeze_days"]),
        ("Feature switches", [f for f in [
            "feature_trainers", "feature_expenses", "feature_sms", "feature_online_payment",
            "feature_multi_branch", "feature_qr_attendance", "feature_website", "feature_body_tracking",
            "feature_workouts", "feature_diet", "feature_classes", "feature_inventory", "feature_shop",
            "feature_lockers", "feature_challenges", "feature_whatsapp"]]),
    ]

    def sections(self):
        for title, names in self.SECTIONS:
            yield title, [self[n] for n in names]
