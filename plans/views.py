from decimal import Decimal, InvalidOperation

from django import forms
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from accounts.utils import FRONT_DESK, STAFF, log_activity, role_required
from members.models import Member
from payments.services import record_payment

from .models import Coupon, Holiday, Plan, Subscription
from .services import apply_holiday, change_plan, create_subscription, remove_holiday, renewal_start_date

DATE = forms.DateInput(attrs={"type": "date"})


class PlanForm(forms.ModelForm):
    class Meta:
        model = Plan
        fields = "__all__"
        widgets = {"color": forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"}),
                   "description": forms.Textarea(attrs={"rows": 4})}


class CouponForm(forms.ModelForm):
    class Meta:
        model = Coupon
        fields = "__all__"
        widgets = {"valid_from": DATE, "valid_to": DATE}

    def clean_code(self):
        return self.cleaned_data["code"].strip().upper()


class HolidayForm(forms.ModelForm):
    class Meta:
        model = Holiday
        fields = ["name", "start_date", "end_date"]
        widgets = {"start_date": DATE, "end_date": DATE}

    def clean(self):
        data = super().clean()
        s, e = data.get("start_date"), data.get("end_date")
        if s and e:
            if e < s:
                raise forms.ValidationError("End date must be on or after the start date.")
            if (e - s).days > 60:
                raise forms.ValidationError("A closure can be at most 61 days.")
            if Holiday.objects.filter(start_date__lte=e, end_date__gte=s).exists():
                raise forms.ValidationError("These dates overlap a holiday that is already added.")
        return data


@role_required("manager")
def holidays(request):
    """Gym closed days. Members' plans are pushed back so they don't lose those days."""
    form = HolidayForm(request.POST or None)
    if request.method == "POST":
        if request.POST.get("delete"):
            h = get_object_or_404(Holiday, pk=request.POST["delete"])
            n = h.credits.count()
            remove_holiday(h)
            log_activity(request.user, "deleted", h)
            messages.success(request, f"{h.name} removed; {n} members' expiry moved back.")
            return redirect("plans:holidays")
        if form.is_valid():
            h = form.save(commit=False)
            h.created_by = request.user
            h.save()
            n = apply_holiday(h)
            log_activity(request.user, "created", h, f"{h.days} days")
            messages.success(request, f"{h.name} added ({h.days} days). Expiry extended for {n} members.")
            return redirect("plans:holidays")
    from django.db.models import Count, Sum

    rows = Holiday.objects.annotate(members=Count("credits"), given=Sum("credits__days"))
    return render(request, "plans/holidays.html", {"form": form, "holidays": rows})


@role_required(*STAFF)
def plan_list(request):
    plans = Plan.objects.filter(is_custom=False)
    return render(request, "plans/list.html", {"plans": plans, "coupons": Coupon.objects.order_by("-valid_to")})


@role_required("manager")
def plan_form(request, pk=None):
    obj = get_object_or_404(Plan, pk=pk) if pk else None
    form = PlanForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        plan = form.save()
        log_activity(request.user, "updated" if pk else "created", plan)
        messages.success(request, "Plan saved.")
        return redirect("plans:list")
    return render(request, "accounts/form.html", {"form": form, "title": "Membership plan"})


@role_required("manager")
def coupon_form(request, pk=None):
    obj = get_object_or_404(Coupon, pk=pk) if pk else None
    form = CouponForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Offer / coupon saved.")
        return redirect("plans:list")
    return render(request, "accounts/form.html", {"form": form, "title": "Offer / coupon"})


def _decimal(value):
    try:
        return Decimal(value or 0)
    except InvalidOperation:
        return Decimal(0)


@role_required(*FRONT_DESK)
def renew(request, member_pk):
    """One-click renew from the member profile."""
    member = get_object_or_404(Member, pk=member_pk)
    if request.method != "POST":
        return redirect("members:detail", pk=member_pk)
    plan = get_object_or_404(Plan, pk=request.POST.get("plan"), is_active=True)
    coupon = None
    code = (request.POST.get("coupon") or "").strip()
    if code:
        coupon = Coupon.objects.filter(code__iexact=code).first()
        if not coupon or not coupon.is_valid():
            messages.error(request, "Coupon is invalid or expired.")
            return redirect("members:detail", pk=member_pk)
    sub = create_subscription(member, plan, renewal_start_date(member), _decimal(request.POST.get("discount")),
                              coupon, request.user)
    paid = _decimal(request.POST.get("paid"))
    if paid > 0:
        record_payment(member, min(paid, sub.final_amount), request.POST.get("method") or "cash", sub, request.user)
    log_activity(request.user, "renewed", member, str(plan))
    messages.success(request, f"Renewed: {plan.name} until {sub.end_date}.")
    return redirect("members:detail", pk=member_pk)


@role_required(*FRONT_DESK)
def change(request, member_pk):
    member = get_object_or_404(Member, pk=member_pk)
    if request.method == "POST":
        plan = get_object_or_404(Plan, pk=request.POST.get("plan"), is_active=True)
        if not member.current_subscription:
            messages.error(request, "No active plan to change. Use renew instead.")
        else:
            sub, credit = change_plan(member, plan, request.user)
            log_activity(request.user, "changed plan", member, f"-> {plan} credit {credit}")
            messages.success(request, f"Plan changed to {plan.name}. Credit applied: {credit}. Due now: {sub.due}.")
    return redirect("members:detail", pk=member_pk)


@role_required("manager")
def cancel_subscription(request, pk):
    sub = get_object_or_404(Subscription, pk=pk)
    if request.method == "POST":
        sub.status = "cancelled"
        sub.save(update_fields=["status"])
        sub.member.refresh_status()
        log_activity(request.user, "cancelled", sub)
        messages.success(request, "Subscription cancelled.")
    return redirect("members:detail", pk=sub.member_id)


@role_required(*STAFF)
def quote(request):
    """AJAX price preview for the renew / add-member forms. plan=custom&custom_value=45&custom_unit=days
    &custom_price=3000 previews a custom duration; start=YYYY-MM-DD previews a chosen start day."""
    from datetime import date

    from django.utils import timezone

    if request.GET.get("plan") == "custom":
        try:
            value = int(request.GET.get("custom_value") or 0)
        except ValueError:
            value = 0
        if not 1 <= value <= 3650:
            return JsonResponse({"ok": False})
        unit = "months" if request.GET.get("custom_unit") == "months" else "days"
        plan = Plan(name="Custom", duration_value=value, duration_unit=unit, price=0)
        price = _decimal(request.GET.get("custom_price"))
    else:
        plan = Plan.objects.filter(pk=request.GET.get("plan") or None).first()
        if not plan:
            return JsonResponse({"ok": False})
        price = plan.price
    member = Member.objects.filter(pk=request.GET.get("member") or None).first()
    first = member is None or not member.subscriptions.exists()
    try:
        start = date.fromisoformat(request.GET.get("start") or "")
    except ValueError:
        start = renewal_start_date(member) if member else timezone.localdate()
    sub = Subscription(member=member, plan=plan, price=price,
                       admission_fee=plan.get_admission_fee() if first else 0,
                       discount=_decimal(request.GET.get("discount")), start_date=start)
    code = (request.GET.get("coupon") or "").strip()
    coupon_msg = ""
    if code:
        coupon = Coupon.objects.filter(code__iexact=code).first()
        if coupon and coupon.is_valid():
            sub.discount += coupon.discount_for(price)
            coupon_msg = f"{coupon.name} applied"
        else:
            coupon_msg = "Invalid coupon"
    sub.calculate()
    return JsonResponse({"ok": True, "price": str(sub.price), "admission": str(sub.admission_fee),
                         "discount": str(sub.discount), "vat": str(sub.vat_amount), "total": str(sub.final_amount),
                         "start": sub.start_date.isoformat(), "end": sub.end_date.isoformat(), "coupon": coupon_msg})
