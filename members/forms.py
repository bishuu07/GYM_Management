from django import forms

from branches.models import Branch
from payments.models import Payment
from plans.models import Coupon, Plan
from trainers.models import Staff

from .models import BodyMeasurement, Freeze, Member, normalize_card

DATE = forms.DateInput(attrs={"type": "date"})


class MemberForm(forms.ModelForm):
    # New members must start a plan (an existing one, or a custom number of days / months) before they get
    # door access or a fingerprint; the first payment can be taken in the same step.
    CUSTOM = "custom"
    # required=False on purpose: the field sits on a hidden wizard step, and a browser "required" check there
    # would silently block saving. clean() enforces it and the page opens the plan step with the message.
    plan = forms.ChoiceField(label="Membership plan (required)", required=False)
    custom_value = forms.IntegerField(required=False, min_value=1, max_value=3650, label="Custom duration")
    custom_unit = forms.ChoiceField(choices=Plan.UNITS, required=False, initial="days", label="Days or months")
    custom_price = forms.DecimalField(required=False, min_value=0, max_digits=10, decimal_places=2,
                                      label="Price for this duration")
    start_date = forms.DateField(required=False, widget=DATE, label="Start date",
                                 help_text="The plan counts from this day (today by default).")
    discount = forms.DecimalField(required=False, min_value=0, initial=0)
    coupon_code = forms.CharField(required=False, max_length=30)
    paid_amount = forms.DecimalField(required=False, min_value=0, label="Amount paid now")
    payment_method = forms.ChoiceField(choices=Payment.METHODS, required=False, initial="cash")
    custom_data = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Member
        fields = [
            "full_name", "gender", "dob", "phone", "email", "photo", "branch",
            "province", "district", "municipality", "ward", "tole", "id_number",
            "emergency_name", "emergency_phone", "blood_group", "medical_notes", "goal", "trainer", "biometric_id", "card_number",
            "joined_date", "notes",
        ]
        widgets = {"dob": DATE, "joined_date": DATE, "medical_notes": forms.Textarea(attrs={"rows": 2}),
                   "notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, request=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["branch"].queryset = Branch.objects.filter(is_active=True)
        self.fields["trainer"].queryset = Staff.objects.filter(is_active=True, role="trainer")
        if request is not None and getattr(request, "branch", None):
            self.fields["branch"].initial = request.branch
        elif not self.instance.pk:
            self.fields["branch"].initial = Branch.objects.filter(is_active=True).first()
        if self.instance.pk:
            for f in ("plan", "custom_value", "custom_unit", "custom_price", "start_date", "discount",
                      "coupon_code", "paid_amount", "payment_method"):
                del self.fields[f]
        else:
            self.fields["plan"].choices = (
                [("", "- Choose a plan -")]
                + [(str(p.pk), f"{p} - {p.price:,.0f}") for p in Plan.objects.filter(is_active=True, is_custom=False)]
                + [(self.CUSTOM, "Custom duration (enter days or months)")])

    def clean_plan(self):
        value = self.cleaned_data.get("plan")
        if value in ("", None, self.CUSTOM):
            return value or None
        plan = Plan.objects.filter(pk=value, is_active=True).first()
        if plan is None:
            raise forms.ValidationError("Choose a plan from the list.")
        return plan

    def clean(self):
        cd = super().clean()
        if self.instance.pk:
            return cd
        plan = cd.get("plan")
        if plan is None and "plan" not in self.errors:
            self.add_error("plan", "Choose a plan, or a custom duration, before saving the member.")
        elif plan == self.CUSTOM:
            if not cd.get("custom_value"):
                self.add_error("custom_value", "How many days or months?")
            if cd.get("custom_price") is None:
                self.add_error("custom_price", "Enter the price for this duration (0 if free).")
        if not cd.get("start_date"):
            from django.utils import timezone

            cd["start_date"] = timezone.localdate()
        return cd

    def clean_phone(self):
        phone = self.cleaned_data["phone"].replace(" ", "").replace("-", "")
        return phone[-10:]

    def clean_biometric_id(self):
        bid = self.cleaned_data.get("biometric_id")
        if bid and Staff.objects.filter(biometric_id=bid).exists():
            raise forms.ValidationError("This device user ID belongs to a staff member.")
        return bid

    def clean_card_number(self):
        raw = (self.cleaned_data.get("card_number") or "").strip()
        if not raw:
            return None
        card = normalize_card(raw)
        if card is None:
            raise forms.ValidationError("Enter the number printed on the card (digits only).")
        if Member.all_objects.filter(card_number=card).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("This card is already given to another member.")
        return card

    def clean_coupon_code(self):
        code = (self.cleaned_data.get("coupon_code") or "").strip().upper()
        if not code:
            return None
        coupon = Coupon.objects.filter(code__iexact=code).first()
        if not coupon or not coupon.is_valid():
            raise forms.ValidationError("Coupon is invalid or expired.")
        return coupon


class MeasurementForm(forms.ModelForm):
    class Meta:
        model = BodyMeasurement
        fields = ["date", "weight", "height", "chest", "waist", "arms", "body_fat", "photo"]
        widgets = {"date": DATE}


class FreezeForm(forms.ModelForm):
    class Meta:
        model = Freeze
        fields = ["start_date", "end_date", "reason"]
        widgets = {"start_date": DATE, "end_date": DATE}

    def __init__(self, *args, max_days=30, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_days = max_days

    def clean(self):
        data = super().clean()
        s, e = data.get("start_date"), data.get("end_date")
        if s and e:
            if e < s:
                raise forms.ValidationError("End date must be after start date.")
            if (e - s).days + 1 > self.max_days:
                raise forms.ValidationError(f"Maximum freeze is {self.max_days} days.")
        return data


class ImportForm(forms.Form):
    file = forms.FileField(help_text="Excel .xlsx with columns: Name, Gender, Phone, Email, DOB, Joined, Address")
    branch = forms.ModelChoiceField(queryset=Branch.objects.filter(is_active=True))
