import uuid
from datetime import date, timedelta
from decimal import Decimal

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from accounts.utils import MONEY, log_activity, role_required
from branches.middleware import for_branch
from gymsettings.models import GymSettings
from gymsettings.nepal import bs_str
from members.models import Member
from plans.models import Subscription
from reports.exporting import export_response

from . import gateways
from .models import Charge, OnlinePayment, Payment
from .pdf import invoice_a4, invoice_thermal
from .services import record_payment


class PaymentForm(forms.Form):
    subscription = forms.ModelChoiceField(queryset=Subscription.objects.none(), required=False,
                                          empty_label="(auto - oldest due)")
    amount = forms.DecimalField(min_value=Decimal("0.01"))
    method = forms.ChoiceField(choices=Payment.METHODS)
    reference = forms.CharField(required=False, label="Transaction ref. (eSewa/Khalti/bank)")
    remarks = forms.CharField(required=False)

    def __init__(self, *args, member=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subscription"].queryset = member.subscriptions.exclude(status="cancelled").select_related("plan")


def _date_range(request):
    today = timezone.localdate()
    try:
        start = date.fromisoformat(request.GET.get("from", ""))
    except ValueError:
        start = today.replace(day=1)
    try:
        end = date.fromisoformat(request.GET.get("to", ""))
    except ValueError:
        end = today
    return start, end


@role_required(*MONEY)
def payment_list(request):
    start, end = _date_range(request)
    qs = for_branch(Payment.objects.filter(is_deleted=False, date__range=(start, end))
                    .select_related("member", "received_by"), request)
    if request.GET.get("method"):
        qs = qs.filter(method=request.GET["method"])
    if request.GET.get("q"):
        q = request.GET["q"]
        qs = qs.filter(Q(member__full_name__icontains=q) | Q(invoice_no__icontains=q) | Q(member__phone__icontains=q))
    totals = qs.aggregate(paid=Sum("amount", filter=Q(kind="payment")), refund=Sum("amount", filter=Q(kind="refund")))
    if request.GET.get("export"):
        rows = [[p.invoice_no, bs_str(p.date), p.date, p.member.full_name, p.member.member_id,
                 p.get_method_display(), p.get_kind_display(), float(p.signed_amount), str(p.received_by or "")]
                for p in qs]
        return export_response(request.GET["export"], "collection",
                               ["Invoice", "Date (BS)", "Date (AD)", "Member", "ID", "Method", "Type", "Amount",
                                "Received by"], rows, f"Collection {start} to {end}")
    page = Paginator(qs, 30).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "payments/list.html", {
        "page": page, "start": start, "end": end, "methods": Payment.METHODS, "querystring": params.urlencode(),
        "total": (totals["paid"] or 0) - (totals["refund"] or 0),
    })


@role_required(*MONEY)
def payment_add(request, member_pk):
    member = get_object_or_404(Member, pk=member_pk)
    form = PaymentForm(request.POST or None, member=member, initial={"amount": member.total_due or None})
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        p = record_payment(member, cd["amount"], cd["method"], cd["subscription"], request.user,
                           cd["remarks"], cd["reference"])
        log_activity(request.user, "created", p)
        messages.success(request, f"Payment {p.invoice_no} recorded.")
        return redirect(f"{reverse('payments:detail', args=[p.pk])}?new=1")
    return render(request, "payments/form.html", {"form": form, "m": member, "title": "Receive payment"})


@role_required(*MONEY)
def refund(request, member_pk):
    member = get_object_or_404(Member, pk=member_pk)
    form = PaymentForm(request.POST or None, member=member)
    if request.method == "POST" and form.is_valid():
        cd = form.cleaned_data
        p = record_payment(member, cd["amount"], cd["method"], cd["subscription"], request.user,
                           cd["remarks"] or "Refund", cd["reference"], kind="refund")
        log_activity(request.user, "refund", p)
        messages.success(request, f"Refund {p.invoice_no} recorded.")
        return redirect("payments:detail", pk=p.pk)
    return render(request, "payments/form.html", {"form": form, "m": member, "title": "Refund", "refund": True})


def _can_view(request, payment):
    u = request.user
    if u.is_gym_staff:
        return True
    return getattr(u, "member_profile", None) == payment.member


@login_required
def payment_detail(request, pk):
    p = get_object_or_404(Payment.objects.select_related("member", "subscription__plan"), pk=pk)
    if not _can_view(request, p):
        return redirect("members:portal")
    from gymsettings.nepal import amount_in_words

    return render(request, "payments/detail.html", {"p": p, "words": amount_in_words(p.amount)})


@login_required
def invoice_pdf(request, pk):
    p = get_object_or_404(Payment, pk=pk)
    if not _can_view(request, p):
        return redirect("members:portal")
    pdf = invoice_thermal(p) if request.GET.get("format") == "thermal" else invoice_a4(p)
    resp = HttpResponse(pdf, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{p.invoice_no}.pdf"'
    return resp


@role_required("manager")
def payment_delete(request, pk):
    p = get_object_or_404(Payment, pk=pk)
    if request.method == "POST":
        p.is_deleted = True
        p.save(update_fields=["is_deleted"])
        log_activity(request.user, "deleted", p)
        messages.success(request, f"Payment {p.invoice_no} voided.")
    return redirect("members:detail", pk=p.member_id)


@role_required(*MONEY)
def dues(request):
    subs = for_branch(Subscription.objects.exclude(status="cancelled")
                      .select_related("member", "plan").filter(member__is_deleted=False), request, "member__branch")
    rows = {}
    for s in subs:
        if s.due > 0:
            r = rows.setdefault(s.member_id, {"m": s.member, "due": Decimal(0), "plans": []})
            r["due"] += s.due
            r["plans"].append(s.plan.name)
    charges = for_branch(Charge.objects.filter(is_deleted=False, member__is_deleted=False).select_related("member"),
                         request, "member__branch")
    for c in charges:
        if c.due > 0:
            r = rows.setdefault(c.member_id, {"m": c.member, "due": Decimal(0), "plans": []})
            r["due"] += c.due
            r["plans"].append(c.description)
    rows = sorted(rows.values(), key=lambda r: -r["due"])
    if request.GET.get("export"):
        return export_response(request.GET["export"], "dues", ["Member ID", "Name", "Phone", "Plans", "Due"],
                               [[r["m"].member_id, r["m"].full_name, r["m"].phone, ", ".join(r["plans"]),
                                 float(r["due"])] for r in rows], "Due list")
    return render(request, "payments/dues.html", {"rows": rows, "total": sum(r["due"] for r in rows)})


@role_required(*MONEY)
def daily_closing(request):
    try:
        day = date.fromisoformat(request.GET.get("date", ""))
    except ValueError:
        day = timezone.localdate()
    qs = for_branch(Payment.objects.filter(is_deleted=False, date=day), request)
    by_method = (qs.values("method").annotate(n=Count("id"),
                                              paid=Sum("amount", filter=Q(kind="payment")),
                                              refund=Sum("amount", filter=Q(kind="refund"))).order_by("method"))
    by_user = qs.values("received_by__username").annotate(total=Sum("amount", filter=Q(kind="payment")))
    labels = dict(Payment.METHODS)
    methods = [{"name": labels.get(r["method"], r["method"]), "n": r["n"],
                "net": (r["paid"] or 0) - (r["refund"] or 0)} for r in by_method]
    cash = next((m["net"] for m in methods if m["name"] == "Cash"), 0)
    from expenses.models import Expense

    expenses = for_branch(Expense.objects.filter(date=day, is_deleted=False), request).aggregate(s=Sum("amount"))["s"] or 0
    from inventory.models import Sale

    walkin = for_branch(Sale.objects.filter(date=day, member__isnull=True, is_void=False), request).aggregate(
        t=Sum("total"))["t"] or 0
    return render(request, "payments/closing.html", {
        "walkin": walkin,
        "day": day, "methods": methods, "by_user": by_user, "payments": qs.select_related("member"),
        "total": sum(m["net"] for m in methods), "cash": cash, "expenses": expenses,
        "prev": day - timedelta(days=1), "next": day + timedelta(days=1),
    })


# ---------------- Online payment (member portal) ----------------
def _member_sub(request, sub_pk):
    member = getattr(request.user, "member_profile", None)
    sub = get_object_or_404(Subscription, pk=sub_pk)
    if not (request.user.is_gym_staff or sub.member == member):
        return None
    return sub


@login_required
def pay_online(request, sub_pk, gateway):
    gym = GymSettings.load()
    sub = _member_sub(request, sub_pk)
    if sub is None or not gym.feature_online_payment or sub.due <= 0 or gateway not in ("esewa", "khalti"):
        messages.error(request, "Online payment is not available.")
        return redirect("members:portal")
    online = OnlinePayment.objects.create(uuid=f"{sub.pk}-{uuid.uuid4().hex[:12]}", gateway=gateway,
                                          subscription=sub, amount=sub.due)
    base = request.build_absolute_uri("/")[:-1]
    if gateway == "esewa":
        fields = gateways.esewa_form_fields(online, base + reverse("payments:esewa_return"),
                                            base + reverse("payments:online_failed"))
        return render(request, "payments/esewa_redirect.html", {"fields": fields, "url": settings.ESEWA_FORM_URL})
    try:
        data = gateways.khalti_initiate(online, base + reverse("payments:khalti_return"), base, sub.member)
        online.gateway_ref = data.get("pidx", "")
        online.save(update_fields=["gateway_ref"])
        return redirect(data["payment_url"])
    except Exception as exc:
        online.status = "failed"
        online.save(update_fields=["status"])
        messages.error(request, f"Could not start Khalti payment ({exc}). Check KHALTI_SECRET_KEY in .env.")
        return redirect("members:portal")


def _complete(online, ref):
    if online.status == "complete":
        return online.payment
    p = record_payment(online.subscription.member, online.amount, online.gateway, online.subscription,
                       remarks="Online payment", reference=ref)
    online.status, online.gateway_ref, online.payment = "complete", ref, p
    online.save()
    return p


@login_required
def esewa_return(request):
    data = gateways.esewa_decode_response(request.GET.get("data", ""))
    online = data and OnlinePayment.objects.filter(uuid=data.get("transaction_uuid"), gateway="esewa").first()
    if not online or data.get("status") != "COMPLETE" or \
            Decimal(str(data.get("total_amount", "0")).replace(",", "")) != online.amount:
        messages.error(request, "eSewa payment could not be verified.")
        return redirect("members:portal")
    p = _complete(online, data.get("transaction_code", ""))
    messages.success(request, f"Payment successful! Receipt {p.invoice_no}.")
    return redirect("payments:detail", pk=p.pk)


@login_required
def khalti_return(request):
    pidx = request.GET.get("pidx", "")
    online = OnlinePayment.objects.filter(gateway_ref=pidx, gateway="khalti").first()
    try:
        data = gateways.khalti_lookup(pidx) if online else {}
    except Exception:
        data = {}
    if not online or data.get("status") != "Completed" or int(data.get("total_amount", 0)) != int(online.amount * 100):
        messages.error(request, "Khalti payment could not be verified.")
        return redirect("members:portal")
    p = _complete(online, data.get("transaction_id", pidx))
    messages.success(request, f"Payment successful! Receipt {p.invoice_no}.")
    return redirect("payments:detail", pk=p.pk)


@login_required
def online_failed(request):
    messages.error(request, "Payment was cancelled or failed. No money was taken.")
    return redirect("members:portal")
