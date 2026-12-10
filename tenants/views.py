from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.db.models import Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from .models import Tenant, TenantInvoice
from .services import provision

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


def _saas_only():
    if not settings.SAAS_MODE:
        raise Http404("SaaS mode is off. Set SAAS_MODE=True in .env")


def _platform_main(request):
    if getattr(request, "tenant", None) is not None:
        raise Http404


def signup(request):
    _saas_only()
    _platform_main(request)
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        t = provision(cd["slug"], cd["gym_name"], cd["owner_username"], cd["password"], cd["owner_email"],
                      cd["owner_phone"], monthly_fee=settings.SAAS_MONTHLY_FEE, trial_days=settings.SAAS_TRIAL_DAYS)
        return render(request, "tenants/welcome.html", {"t": t, "url": t.url(request)})
    return render(request, "tenants/signup.html", {"form": form, "fee": settings.SAAS_MONTHLY_FEE,
                                                   "trial": settings.SAAS_TRIAL_DAYS})


@user_passes_test(lambda u: u.is_superuser, login_url="/accounts/login/")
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
