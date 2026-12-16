import json
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.urls import reverse
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.utils import STAFF, role_required
from attendance.models import Attendance
from branches.middleware import for_branch
from expenses.models import Expense
from gymsettings.nepal import BS_MONTHS, bs_month_range, bs_str, fiscal_year, to_bs
from members.models import Member
from payments.models import Payment
from plans.models import Subscription
from trainers.models import Staff

from .exporting import export_response


def _net(qs):
    agg = qs.aggregate(p=Sum("amount", filter=Q(kind="payment")), r=Sum("amount", filter=Q(kind="refund")))
    return (agg["p"] or Decimal(0)) - (agg["r"] or Decimal(0))


def _last_bs_months(n=12):
    bs = to_bs(timezone.localdate())
    y, m = bs.year, bs.month
    out = []
    for _ in range(n):
        start, end = bs_month_range(y, m)
        out.append((f"{BS_MONTHS[m - 1][:3]} {str(y)[-2:]}", start, end))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


@role_required(*STAFF)
def dashboard(request):
    today = timezone.localdate()
    bs = to_bs(today)
    month_start, month_end = bs_month_range(bs.year, bs.month)
    members = for_branch(Member.objects.all(), request)
    payments = for_branch(Payment.objects.filter(is_deleted=False), request)
    attendance = for_branch(Attendance.objects.all(), request)
    expenses = for_branch(Expense.objects.filter(is_deleted=False), request)

    # refresh statuses that may have changed since last daily job (cheap for small gyms)
    for m in members.filter(status__in=[Member.ACTIVE, Member.FROZEN, Member.PENDING]):
        m.refresh_status()

    status_counts = dict(members.values_list("status").annotate(n=Count("id")))
    expiring = (members.filter(subscriptions__status="active",
                               subscriptions__end_date__range=(today, today + timedelta(days=7)),
                               status=Member.ACTIVE)
                .distinct()[:10])
    expired_recent = members.filter(status=Member.EXPIRED)[:5]

    months = _last_bs_months(12)
    revenue = [float(_net(payments.filter(date__range=(s, e)))) for _, s, e in months]
    expense_series = [float(expenses.filter(date__range=(s, e)).aggregate(t=Sum("amount"))["t"] or 0)
                      for _, s, e in months]

    plan_rows = (for_branch(Subscription.objects.filter(status="active", end_date__gte=today), request,
                            "member__branch")
                 .values("plan__name", "plan__color").annotate(n=Count("id")).order_by("-n"))
    gender = dict(members.exclude(status=Member.LEFT).values_list("gender").annotate(n=Count("id")))
    days14 = [today - timedelta(days=i) for i in range(13, -1, -1)]
    att_map = dict(attendance.filter(date__gte=days14[0]).values_list("date").annotate(n=Count("id")))

    birthdays = []
    for m in members.exclude(dob=None).exclude(status=Member.LEFT).only("id", "full_name", "dob", "photo", "member_id"):
        d = to_bs(m.dob)
        if d and (d.month, d.day) == (bs.month, bs.day):
            birthdays.append(m)

    due_total = Decimal(0)
    for s in for_branch(Subscription.objects.exclude(status="cancelled"), request, "member__branch").filter(
            member__is_deleted=False):
        due_total += s.due

    charts = {
        "months": [lbl for lbl, _, _ in months], "revenue": revenue, "expenses": expense_series,
        "plans": {"labels": [r["plan__name"] for r in plan_rows], "data": [r["n"] for r in plan_rows],
                  "colors": [r["plan__color"] for r in plan_rows]},
        "gender": {"labels": ["Male", "Female", "Other"],
                   "data": [gender.get("M", 0), gender.get("F", 0), gender.get("O", 0)]},
        "attendance": {"labels": [bs_str(d)[5:] for d in days14], "data": [att_map.get(d, 0) for d in days14]},
    }
    return render(request, "reports/dashboard.html", {
        "total": members.exclude(status=Member.LEFT).count(),
        "active": status_counts.get(Member.ACTIVE, 0),
        "expired": status_counts.get(Member.EXPIRED, 0),
        "frozen": status_counts.get(Member.FROZEN, 0),
        "new_month": members.filter(joined_date__range=(month_start, month_end)).count(),
        "today_collection": _net(payments.filter(date=today)),
        "month_revenue": _net(payments.filter(date__range=(month_start, month_end))),
        "month_expense": expenses.filter(date__range=(month_start, month_end)).aggregate(t=Sum("amount"))["t"] or 0,
        "today_checkins": attendance.filter(date=today).count(),
        "inside": attendance.filter(date=today, check_out__isnull=True).count(),
        "expiring": expiring, "expired_recent": expired_recent, "birthdays": birthdays, "due_total": due_total,
        "recent_payments": payments.select_related("member")[:6],
        "bs_month": f"{BS_MONTHS[bs.month - 1]} {bs.year}",
        "charts_json": json.dumps(charts),
    })


REPORTS = {
    "expiry": "Expiry report",
    "attendance": "Attendance summary",
    "joins": "New joins",
    "left": "Left / inactive members",
    "trainers": "Trainer report",
    "profit": "Profit & loss",
}


def _range(request):
    today = timezone.localdate()
    if request.GET.get("fy"):
        _, s, e = fiscal_year(today if request.GET["fy"] == "current" else today - timedelta(days=365))
        return s, e
    try:
        s = date.fromisoformat(request.GET.get("from", ""))
    except ValueError:
        s = today.replace(day=1) if request.resolver_match.kwargs.get("kind") != "expiry" else today
    try:
        e = date.fromisoformat(request.GET.get("to", ""))
    except ValueError:
        e = today if request.resolver_match.kwargs.get("kind") != "expiry" else today + timedelta(days=30)
    return s, e


@role_required("manager", "accountant", "receptionist")
def report(request, kind):
    if kind == "collection":
        return redirect(f"{reverse('payments:list')}?{request.GET.urlencode()}")
    if kind == "dues":
        return redirect("payments:dues")
    if kind == "expenses":
        return redirect("expenses:list")
    if kind not in REPORTS:
        return redirect("reports:index")
    start, end = _range(request)
    members = for_branch(Member.objects.all(), request)
    headers, rows, extra = [], [], {}

    if kind == "expiry":
        subs = (for_branch(Subscription.objects.filter(status="active", end_date__range=(start, end)), request,
                           "member__branch").select_related("member", "plan").order_by("end_date"))
        headers = ["Member ID", "Name", "Phone", "Plan", "Expiry (BS)", "Expiry (AD)", "Days left", "Due"]
        rows = [[s.member.member_id, s.member.full_name, s.member.phone, s.plan.name, bs_str(s.end_date),
                 s.end_date, (s.end_date - timezone.localdate()).days, float(s.due)] for s in subs]
    elif kind == "attendance":
        qs = (members.annotate(visits=Count("attendance", filter=Q(attendance__date__range=(start, end))))
              .filter(visits__gt=0).order_by("-visits"))
        headers = ["Member ID", "Name", "Phone", "Visits"]
        rows = [[m.member_id, m.full_name, m.phone, m.visits] for m in qs]
    elif kind == "joins":
        qs = members.filter(joined_date__range=(start, end)).order_by("joined_date")
        headers = ["Member ID", "Name", "Phone", "Gender", "Joined (BS)", "Status"]
        rows = [[m.member_id, m.full_name, m.phone, m.get_gender_display(), bs_str(m.joined_date),
                 m.get_status_display()] for m in qs]
    elif kind == "left":
        qs = members.filter(status__in=[Member.LEFT, Member.EXPIRED])
        headers = ["Member ID", "Name", "Phone", "Status", "Last expiry (BS)"]
        rows = []
        for m in qs:
            last = m.subscriptions.exclude(status="cancelled").order_by("-end_date").first()
            rows.append([m.member_id, m.full_name, m.phone, m.get_status_display(),
                         bs_str(last.end_date) if last else ""])
    elif kind == "trainers":
        from trainers.views import pt_commission

        headers = ["Name", "Role", "PT members", "PT commission (period)", "Salary"]
        rows = [[s.name, s.get_role_display(), s.pt_members.count(), float(pt_commission(s, start, end)),
                 float(s.salary)] for s in for_branch(Staff.objects.filter(is_active=True), request)]
    elif kind == "profit":
        payments = for_branch(Payment.objects.filter(is_deleted=False), request)
        expenses = for_branch(Expense.objects.filter(is_deleted=False), request)
        from inventory.models import Sale

        walkin = for_branch(Sale.objects.filter(member__isnull=True, is_void=False), request)
        headers = ["BS month", "From", "To", "Income", "Expense", "Profit"]
        bs_s, bs_e = to_bs(start), to_bs(end)
        y, m = bs_s.year, bs_s.month
        tot_i = tot_e = Decimal(0)
        while (y, m) <= (bs_e.year, bs_e.month):
            ms, me = bs_month_range(y, m)
            ms, me = max(ms, start), min(me, end)
            inc = _net(payments.filter(date__range=(ms, me))) + (walkin.filter(date__range=(ms, me)).aggregate(
                t=Sum("total"))["t"] or Decimal(0))
            exp = expenses.filter(date__range=(ms, me)).aggregate(t=Sum("amount"))["t"] or Decimal(0)
            tot_i += inc
            tot_e += exp
            rows.append([f"{BS_MONTHS[m - 1]} {y}", ms, me, float(inc), float(exp), float(inc - exp)])
            m += 1
            if m == 13:
                y, m = y + 1, 1
        rows.append(["TOTAL", "", "", float(tot_i), float(tot_e), float(tot_i - tot_e)])
        extra["chart_json"] = json.dumps({"labels": [r[0] for r in rows[:-1]], "income": [r[3] for r in rows[:-1]],
                                          "expense": [r[4] for r in rows[:-1]]})

    if request.GET.get("export"):
        return export_response(request.GET["export"], kind, headers, rows, f"{REPORTS[kind]} {start} to {end}")
    params = request.GET.copy()
    return render(request, "reports/report.html", {
        "kind": kind, "title": REPORTS[kind], "headers": headers, "rows": rows, "start": start, "end": end,
        "reports": REPORTS, "querystring": params.urlencode(), "fy_label": fiscal_year()[0], **extra,
    })


@role_required("manager", "accountant", "receptionist")
def index(request):
    return render(request, "reports/index.html", {"reports": REPORTS})
