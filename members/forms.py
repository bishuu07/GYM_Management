from django import forms

from branches.models import Branch
from payments.models import Payment
from plans.models import Coupon, Plan
from trainers.models import Staff

from .models import BodyMeasurement, Freeze, Member, normalize_card

DATE = forms.DateInput(attrs={"type": "date"})


class MemberForm(forms.ModelForm):
    # Optional: start a plan and take first payment in the same step
    plan = forms.ModelChoiceField(queryset=Plan.objects.filter(is_active=True), required=False)
    start_date = forms.DateField(required=False, widget=DATE)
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
            for f in ("plan", "start_date", "discount", "coupon_code", "paid_amount", "payment_method"):
                del self.fields[f]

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
