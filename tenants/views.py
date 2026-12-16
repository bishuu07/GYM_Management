import re
from functools import wraps

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.db.models import Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import Tenant, TenantInvoice
from .services import (approve, generate_password, gym_stats, provision, register, reject, reset_owner_password,
                       suggest_username)

RESERVED = {"www", "admin", "api", "app", "mail", "static", "media", "saas", "g"}


def _clean_username(value):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", value):
        raise forms.ValidationError("Letters, numbers, _ . - only.")
    return value


class SignupForm(forms.Form):
    gym_name = forms.CharField(max_length=120)
    slug = forms.SlugField(max_length=40, label="Choose your gym's web address",
                           help_text="Lowercase letters, numbers and dashes, e.g. powerhouse")
    owner_name = forms.CharField(max_length=120, label="Your full name")
    owner_phone = forms.CharField(max_length=15, label="Mobile number")
    owner_email = forms.EmailField(required=False, label="Email (optional)")
    address = forms.CharField(max_length=200, required=False, label="Gym address / city")
    owner_username = forms.CharField(max_length=60, label="Choose a login username")
    password = forms.CharField(widget=forms.PasswordInput, min_length=8, label="Choose a password")
    note = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), required=False, max_length=1000,
                           label="Anything we should know? (optional)")

    def clean_slug(self):
        slug = self.cleaned_data["slug"].lower()
        if not re.fullmatch(r"[a-z0-9-]+", slug):
            raise forms.ValidationError("Use only lowercase letters, numbers and dashes (no _ or spaces).")
        if slug in RESERVED or Tenant.objects.using("registry").filter(slug=slug).exists():
            raise forms.ValidationError("That address is taken - try another.")
        return slug

    def clean_owner_username(self):
        return _clean_username(self.cleaned_data["owner_username"].strip())

    def clean_password(self):
        from django.contrib.auth.password_validation import validate_password

        validate_password(self.cleaned_data["password"])
        return self.cleaned_data["password"]


class AddGymForm(forms.Form):
    """Super admin adds a gym; the owner login is generated and shown once."""
    gym_name = forms.CharField(max_length=120)
    slug = forms.SlugField(max_length=40, label="Web address",
                           help_text="Lowercase letters, numbers and dashes, e.g. powerhouse")
    owner_name = forms.CharField(max_length=120, label="Owner full name")
    owner_phone = forms.CharField(max_length=15)
    owner_email = forms.EmailField(required=False)
    owner_username = forms.CharField(max_length=60, required=False, label="Owner login username",
                                     help_text="Leave empty to generate one (e.g. powerhouse_admin)")
    monthly_fee = forms.DecimalField(max_digits=10, decimal_places=2, min_value=0, initial=settings.SAAS_MONTHLY_FEE)
    trial_days = forms.IntegerField(min_value=0, max_value=365, initial=settings.SAAS_TRIAL_DAYS,
                                    label="Free trial (days)")
    domain = forms.CharField(max_length=120, required=False, label="Custom domain (optional)")

    clean_slug = SignupForm.clean_slug

    def clean_owner_username(self):
        u = self.cleaned_data["owner_username"].strip()
        return _clean_username(u) if u else u

    def clean_domain(self):
        d = self.cleaned_data["domain"].strip().lower().removeprefix("http://").removeprefix("https://").strip("/")
        if d and Tenant.objects.using("registry").filter(domain=d).exists():
            raise forms.ValidationError("Another gym already uses this domain.")
        return d


def _saas_only():
    if not settings.SAAS_MODE:
        raise Http404("SaaS mode is off. Set SAAS_MODE=True in .env")


def _platform_main(request):
    if getattr(request, "tenant", None) is not None:
        raise Http404


def signup(request):
    """Public gym registration. It only creates a *pending* request: the gym gets no database, website or
    working login until the platform admin approves it on the SaaS dashboard."""
    _saas_only()
    _platform_main(request)
    if not settings.SAAS_PUBLIC_SIGNUP:
        raise Http404("Gyms are added by the platform admin.")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        t = register(cd["slug"], cd["gym_name"], cd["owner_username"], cd["password"], owner_name=cd["owner_name"],
                     owner_email=cd["owner_email"], owner_phone=cd["owner_phone"], address=cd["address"],
                     note=cd["note"])
        return render(request, "tenants/welcome.html", {"t": t, "url": t.url(request)})
    return render(request, "tenants/signup.html", {"form": form, "fee": settings.SAAS_MONTHLY_FEE,
                                                   "trial": settings.SAAS_TRIAL_DAYS})


def superadmin_required(view):
    """Platform admin only. A logged-in non-admin gets a clear refusal instead of being sent to the login
    page, which would bounce them straight back here forever."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.is_superuser:
            return render(request, "tenants/not_admin.html", status=403)
        return view(request, *args, **kwargs)
    return wrapper


def _credentials(request, tenant, username, password, new):
    return render(request, "tenants/credentials.html", {
        "t": tenant, "url": tenant.url(request), "username": username, "password": password, "new": new})


@superadmin_required
def add_gym(request):
    _saas_only()
    _platform_main(request)
    form = AddGymForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        username = cd["owner_username"] or suggest_username(cd["slug"])
        password = generate_password()
        t = provision(cd["slug"], cd["gym_name"], username, password, cd["owner_email"], cd["owner_phone"],
                      monthly_fee=cd["monthly_fee"], trial_days=cd["trial_days"], domain=cd["domain"],
                      owner_name=cd["owner_name"], must_change_password=True)
        messages.success(request, f"{t.name} created.")
        return _credentials(request, t, username, password, new=True)
    return render(request, "accounts/form.html", {
        "form": form, "title": "Add a gym",
        "help": "Creates the gym's own database, website and owner login. You will see the username and a "
                "generated password once - send them to the owner. They must change the password on first login."})


@superadmin_required
def dashboard(request):
    _saas_only()
    _platform_main(request)
    if request.method == "POST":
        return _dashboard_action(request)

    registry = Tenant.objects.using("registry")
    pending = list(registry.filter(status=Tenant.PENDING).order_by("created_at"))
    for t in pending:
        t.link = t.url(request)
    gyms = list(registry.filter(status=Tenant.APPROVED))
    for t in gyms:
        t.link = t.url(request)
        t.stats = gym_stats(t)
    live = [t for t in gyms if t.is_active and t.is_paid]
    month_start = timezone.localdate().replace(day=1)
    invoices = TenantInvoice.objects.using("registry")
    return render(request, "tenants/dashboard.html", {
        "pending": pending, "gyms": gyms,
        "counts": {
            "total": len(gyms), "live": len(live), "pending": len(pending),
            "suspended": sum(1 for t in gyms if not t.is_active),
            "unpaid": sum(1 for t in gyms if t.is_active and not t.is_paid),
            "expiring": sum(1 for t in live if t.days_left <= 7),
        },
        "mrr": sum(t.monthly_fee for t in live),
        "revenue": invoices.aggregate(s=Sum("amount"))["s"] or 0,
        "revenue_month": invoices.filter(paid_on__gte=month_start).aggregate(s=Sum("amount"))["s"] or 0,
        "members_total": sum(t.stats["active_members"] for t in gyms),
        "gym_income_month": sum(t.stats["income_month"] for t in gyms),
        "invoices": invoices.select_related("tenant")[:15],
    })


def _dashboard_action(request):
    t = get_object_or_404(Tenant.objects.using("registry"), pk=request.POST.get("tenant"))
    action = request.POST.get("action")
    if action == "approve":
        try:
            fee, days = request.POST.get("monthly_fee"), request.POST.get("trial_days")
            approve(t, monthly_fee=float(fee) if fee else None, trial_days=int(days) if days else None)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"{t.name} approved. The owner can log in at {t.url(request)}accounts/login/ "
                                      f"as '{t.owner_username}' with the password they chose.")
    elif action == "reject":
        try:
            reject(t)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Registration from {t.name} rejected and removed.")
    elif t.is_pending:
        messages.error(request, f"{t.name} is still waiting for approval.")
    elif action == "pay":
        months = max(1, int(request.POST.get("months") or 1))
        TenantInvoice.record(t, months, method=request.POST.get("method", "cash"),
                             reference=request.POST.get("reference", ""))
        messages.success(request, f"{t.name} paid for {months} month(s) - active until {t.paid_until}.")
    elif action == "reset":
        try:
            username, password = reset_owner_password(t)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("tenants:dashboard")
        return _credentials(request, t, username, password, new=False)
    elif action == "toggle":
        t.is_active = not t.is_active
        t.save(update_fields=["is_active"])
        messages.success(request, f"{t.name} {'activated' if t.is_active else 'suspended'}.")
    return redirect("tenants:dashboard")
