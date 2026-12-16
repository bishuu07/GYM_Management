import re

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.db.models import Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from .models import Tenant, TenantInvoice
from .services import generate_password, provision, reset_owner_password, suggest_username

RESERVED = {"www", "admin", "api", "app", "mail", "static", "media", "saas"}


class SignupForm(forms.Form):
    gym_name = forms.CharField(max_length=120)
    slug = forms.SlugField(max_length=40, label="Choose your web address",
                           help_text=f"yourgym.{settings.SAAS_BASE_DOMAIN}")
    owner_username = forms.CharField(max_length=60, label="Owner login username")
    owner_phone = forms.CharField(max_length=15)
    owner_email = forms.EmailField(required=False)
    password = forms.CharField(widget=forms.PasswordInput, min_length=8)

    def clean_slug(self):
        slug = self.cleaned_data["slug"].lower()
        if slug in RESERVED or Tenant.objects.using("registry").filter(slug=slug).exists():
            raise forms.ValidationError("That address is taken - try another.")
        return slug


class AddGymForm(forms.Form):
    """Super admin adds a gym; the owner login is generated and shown once."""
    gym_name = forms.CharField(max_length=120)
    slug = forms.SlugField(max_length=40, label="Web address",
                           help_text=f"Lowercase, e.g. powerhouse → powerhouse.{settings.SAAS_BASE_DOMAIN}")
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
        if u and not re.fullmatch(r"[A-Za-z0-9_.-]+", u):
            raise forms.ValidationError("Letters, numbers, _ . - only.")
        return u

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
    _saas_only()
    _platform_main(request)
    if not settings.SAAS_PUBLIC_SIGNUP:
        raise Http404("Gyms are added by the platform admin.")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        t = provision(cd["slug"], cd["gym_name"], cd["owner_username"], cd["password"], cd["owner_email"],
                      cd["owner_phone"], monthly_fee=settings.SAAS_MONTHLY_FEE, trial_days=settings.SAAS_TRIAL_DAYS)
        return render(request, "tenants/welcome.html", {"t": t, "url": t.url(request)})
    return render(request, "tenants/signup.html", {"form": form, "fee": settings.SAAS_MONTHLY_FEE,
                                                   "trial": settings.SAAS_TRIAL_DAYS})


superadmin_required = user_passes_test(lambda u: u.is_superuser, login_url="/accounts/login/")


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
        t = get_object_or_404(Tenant.objects.using("registry"), pk=request.POST.get("tenant"))
        if request.POST.get("action") == "pay":
            months = max(1, int(request.POST.get("months") or 1))
            TenantInvoice.record(t, months, method=request.POST.get("method", "cash"),
                                 reference=request.POST.get("reference", ""))
            messages.success(request, f"{t.name} paid for {months} month(s) - active until {t.paid_until}.")
        elif request.POST.get("action") == "reset":
            try:
                username, password = reset_owner_password(t)
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect("tenants:dashboard")
            return _credentials(request, t, username, password, new=False)
        elif request.POST.get("action") == "toggle":
            t.is_active = not t.is_active
            t.save(update_fields=["is_active"])
            messages.success(request, f"{t.name} {'activated' if t.is_active else 'suspended'}.")
        return redirect("tenants:dashboard")
    tenants = list(Tenant.objects.using("registry").all())
    for t in tenants:
        t.link = t.url(request)
    return render(request, "tenants/dashboard.html", {
        "tenants": tenants, "mrr": sum(t.monthly_fee for t in tenants if t.is_active and t.is_paid),
        "revenue": TenantInvoice.objects.using("registry").aggregate(s=Sum("amount"))["s"] or 0,
        "invoices": TenantInvoice.objects.using("registry").select_related("tenant")[:15],
    })
