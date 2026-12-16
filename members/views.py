import io
import json
from datetime import timedelta

import qrcode
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import get_random_string
from openpyxl import load_workbook

from accounts.models import User
from accounts.utils import FRONT_DESK, STAFF, log_activity, role_required
from attendance.biometric import queue_push
from branches.middleware import for_branch
from branches.models import Branch
from gymsettings.models import GymSettings
from gymsettings.nepal import bs_str
from notifications.services import notify_member
from payments.models import Payment
from payments.services import record_payment
from plans.services import create_subscription, custom_plan
from reports.exporting import export_response

from .forms import FreezeForm, ImportForm, MeasurementForm, MemberForm
from .models import Member
from .pdf import id_card_pdf


def filtered_members(request):
    from django.db.models import Prefetch

    from plans.models import Subscription

    qs = for_branch(Member.objects.select_related("branch").prefetch_related(
        Prefetch("subscriptions", to_attr="active_subs",
                 queryset=Subscription.objects.filter(status="active").select_related("plan").order_by("-end_date")),
        "charges"), request)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(full_name__icontains=q) | Q(phone__icontains=q) | Q(member_id__icontains=q)
                       | Q(email__icontains=q))
    for field in ("status", "gender"):
        if request.GET.get(field):
            qs = qs.filter(**{field: request.GET[field]})
    if request.GET.get("plan"):
        qs = qs.filter(subscriptions__plan_id=request.GET["plan"], subscriptions__status="active")
    if request.GET.get("shift"):
        qs = qs.filter(subscriptions__plan__shift=request.GET["shift"], subscriptions__status="active")
    if request.GET.get("expiring"):
        today = timezone.localdate()
        qs = qs.filter(subscriptions__status="active",
                       subscriptions__end_date__range=(today, today + timedelta(days=7)))
    return qs.distinct()


@role_required(*STAFF)
def member_list(request):
    qs = filtered_members(request)
    fmt = request.GET.get("export")
    if fmt:
        headers = ["Member ID", "Name", "Gender", "Phone", "Email", "Branch", "Status", "Plan", "Expiry (BS)",
                   "Expiry (AD)", "Due"]
        rows = []
        for m in qs:
            sub = m.current_subscription
            rows.append([m.member_id, m.full_name, m.get_gender_display(), m.phone, m.email, m.branch.name,
                         m.get_status_display(), sub.plan.name if sub else "", bs_str(m.expiry_date),
                         m.expiry_date or "", float(m.total_due)])
        return export_response(fmt, "members", headers, rows, "Members")
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    if request.GET.get("partial"):
        resp = render(request, "members/_rows.html", {"page": page})
        resp["X-Total"] = str(page.paginator.count)
        return resp
    from plans.models import Plan

    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "members/list.html", {
        "page": page, "statuses": Member.STATUSES, "plans": Plan.objects.filter(is_active=True),
        "querystring": params.urlencode(), "total": qs.count(),
    })


@role_required(*FRONT_DESK)
def member_create(request):
    gym = GymSettings.load()
    initial = {"full_name": request.GET.get("name", ""), "phone": request.GET.get("phone", ""),
               "email": request.GET.get("email", ""), "plan": request.GET.get("plan") or None,
               "start_date": timezone.localdate(), "discount": 0}
    form = MemberForm(request.POST or None, request.FILES or None, request=request, initial=initial)
    if request.method == "POST" and form.is_valid():
        member = form.save(commit=False)
        member.custom_fields = _custom_fields(request)
        member.save()
        log_activity(request.user, "created", member)
        cd = form.cleaned_data
        if cd.get("plan"):
            plan, price = cd["plan"], None
            if plan == MemberForm.CUSTOM:
                plan, price = custom_plan(cd["custom_value"], cd["custom_unit"]), cd["custom_price"]
            sub = create_subscription(member, plan, cd.get("start_date"), cd.get("discount") or 0,
                                      cd.get("coupon_code"), request.user, price=price)
            if cd.get("paid_amount"):
                record_payment(member, cd["paid_amount"], cd.get("payment_method") or "cash", sub, request.user)
        member.refresh_status()
        notify_member(member, "welcome")
        messages.success(request, f"{member.full_name} added as {member.member_id}.")
        return _to_detail(request, member)
    return render(request, "members/form.html", {"form": form, "title": "Add member", "gym": gym,
                                                 "custom_keys": _custom_keys()})


@role_required(*FRONT_DESK)
def member_edit(request, pk):
    member = get_object_or_404(Member, pk=pk)
    form = MemberForm(request.POST or None, request.FILES or None, instance=member, request=request)
    if request.method == "POST" and form.is_valid():
        member = form.save(commit=False)
        member.custom_fields = _custom_fields(request)
        member.save()
        if {"card_number", "biometric_id"} & set(form.changed_data):
            queue_push(member)  # write the new card to the door device
        log_activity(request.user, "updated", member)
        messages.success(request, "Member updated.")
        return _to_detail(request, member)
    return render(request, "members/form.html", {"form": form, "title": f"Edit {member.full_name}",
                                                 "member": member, "custom_keys": _custom_keys(member)})


def _to_detail(request, member):
    """After saving: the profile, or (Save & enroll fingerprint) the profile with the enrol popup running."""
    url = reverse("members:detail", args=[member.pk])
    return redirect(url + "?enroll=1" if request.POST.get("enroll") else url)


def _custom_keys(member=None):
    """Custom field names already used by this gym (e.g. 'Occupation', 'Referred by')."""
    keys = set()
    for cf in Member.objects.exclude(custom_fields={}).values_list("custom_fields", flat=True)[:200]:
        keys.update(cf.keys())
    if member:
        keys.update(member.custom_fields.keys())
    return sorted(keys)


def _custom_fields(request):
    data = {}
    for key, value in zip(request.POST.getlist("cf_key"), request.POST.getlist("cf_value")):
        key, value = key.strip()[:40], value.strip()[:200]
        if key and value:
            data[key] = value
    return data


@role_required(*STAFF)
def member_detail(request, pk):
    member = get_object_or_404(Member.objects.select_related("branch", "trainer", "user"), pk=pk)
    member.refresh_status()
    gym = GymSettings.load()
    subs = member.subscriptions.select_related("plan")
    payments = member.payments.filter(is_deleted=False).select_related("received_by")[:20]
    since = timezone.localdate() - timedelta(days=180)
    att_dates = list(member.attendance.filter(date__gte=since).values_list("date", flat=True))
    measurements = list(member.measurements.order_by("date"))
    from plans.models import Plan

    return render(request, "members/detail.html", {
        "m": member, "subs": subs, "payments": payments, "gym": gym,
        "attendance_json": json.dumps([d.isoformat() for d in att_dates]),
        "attendance_count": len(att_dates),
        "measurements": measurements[::-1],
        "chart_json": json.dumps({"labels": [bs_str(x.date) for x in measurements],
                                  "weight": [float(x.weight) for x in measurements]}),
        "measure_form": MeasurementForm(initial={"date": timezone.localdate()}),
        "freeze_form": FreezeForm(initial={"start_date": timezone.localdate()}),
        "plans": Plan.objects.filter(is_active=True),
        "branches": Branch.objects.filter(is_active=True).exclude(pk=member.branch_id),
        "freezes": member.freezes.order_by("-start_date")[:5],
        "holiday_credits": member.holiday_credits.select_related("holiday").order_by("-holiday__start_date")[:5],
        "methods": Payment.METHODS,
        "wa_text": _wa_text(member, gym),
        "charges": [c for c in member.charges.filter(is_deleted=False)[:10]],
        **_training_context(member),
    })


def _wa_text(member, gym):
    first = member.full_name.split()[0]
    due = member.total_due
    if due:
        return f"Namaste {first}, you have a due of {gym.currency_symbol} {due:,.0f} at {gym.name}. Thank you!"
    if member.expiry_date and member.days_left is not None and member.days_left <= 7:
        return f"Namaste {first}, your {gym.name} membership expires on {bs_str(member.expiry_date)} BS. Renew soon!"
    return f"Namaste {first}! - {gym.name}"


def _training_context(member):
    from workouts.models import DietPlan, WorkoutPlan

    mw = member.workouts.filter(is_active=True).select_related("plan").first()
    md = member.diets.filter(is_active=True).select_related("diet").first()
    return {
        "member_workout": mw, "member_diet": md,
        "wod": mw.day_for(timezone.localdate()) if mw else None,
        "workout_templates": WorkoutPlan.objects.filter(is_template=True),
        "diet_templates": DietPlan.objects.filter(is_template=True),
    }


@role_required("manager")
def member_delete(request, pk):
    member = get_object_or_404(Member, pk=pk)
    if request.method == "POST":
        member.is_deleted = True
        member.save(update_fields=["is_deleted"])
        queue_push(member)  # shut the door for them
        log_activity(request.user, "deleted", member)
        messages.success(request, f"{member.full_name} moved to trash.")
        return redirect("members:list")
    return redirect("members:detail", pk=pk)


@role_required(*FRONT_DESK)
def member_mark_left(request, pk):
    member = get_object_or_404(Member, pk=pk)
    if request.method == "POST":
        member.status = Member.ACTIVE if member.status == Member.LEFT else Member.LEFT
        member.save(update_fields=["status"])
        if member.status != Member.LEFT:
            member.refresh_status()
        queue_push(member)
        log_activity(request.user, "updated", member, f"status -> {member.status}")
    return redirect("members:detail", pk=pk)


@role_required(*STAFF)
def add_measurement(request, pk):
    member = get_object_or_404(Member, pk=pk)
    form = MeasurementForm(request.POST, request.FILES)
    if form.is_valid():
        mm = form.save(commit=False)
        mm.member = member
        mm.save()
        messages.success(request, f"Measurement saved. BMI: {mm.bmi or '-'}")
    else:
        messages.error(request, "Please check the measurement values.")
    return redirect(reverse("members:detail", args=[pk]) + "#progress")


@role_required(*FRONT_DESK)
def freeze(request, pk):
    member = get_object_or_404(Member, pk=pk)
    gym = GymSettings.load()
    if not gym.freeze_allowed:
        messages.error(request, "Freezing is disabled in gym settings.")
        return redirect("members:detail", pk=pk)
    if not member.current_subscription:
        messages.error(request, "Member has no active plan to freeze.")
        return redirect("members:detail", pk=pk)
    form = FreezeForm(request.POST, max_days=gym.max_freeze_days)
    if form.is_valid():
        fr = form.save(commit=False)
        fr.member = member
        fr.created_by = request.user
        fr.save()
        fr.apply()
        log_activity(request.user, "freeze", member, f"{fr.days} days")
        messages.success(request, f"Membership on hold for {fr.days} days; expiry extended by "
                                  f"{fr.credited_days} days.")
    else:
        messages.error(request, " ".join(form.non_field_errors()) or "Invalid freeze dates.")
    return redirect("members:detail", pk=pk)


@role_required(*FRONT_DESK)
def unfreeze(request, pk):
    member = get_object_or_404(Member, pk=pk)
    if request.method == "POST":
        fr = member.freezes.filter(cancelled=False, end_date__gte=timezone.localdate()).order_by("start_date").first()
        if fr:
            fr.unfreeze_now()
            messages.success(request, "Membership unfrozen.")
    return redirect("members:detail", pk=pk)


@role_required("manager")
def transfer(request, pk):
    member = get_object_or_404(Member, pk=pk)
    branch = Branch.objects.filter(pk=request.POST.get("branch"), is_active=True).first()
    if request.method == "POST" and branch:
        old = member.branch
        member.branch = branch
        member.save(update_fields=["branch"])
        log_activity(request.user, "transfer", member, f"{old} -> {branch}")
        messages.success(request, f"Transferred to {branch}.")
    return redirect("members:detail", pk=pk)


@role_required(*FRONT_DESK)
def create_portal_login(request, pk):
    member = get_object_or_404(Member, pk=pk)
    if request.method == "POST" and not member.user:
        password = get_random_string(8, "abcdefghjkmnpqrstuvwxyz23456789")
        username = member.member_id.lower()
        user = User.objects.create_user(username=username, password=password, role=User.MEMBER,
                                        first_name=member.full_name.split()[0], email=member.email,
                                        phone=member.phone, branch=member.branch)
        member.user = user
        member.save(update_fields=["user"])
        messages.success(request, f"Portal login created. Username: {username}  Password: {password} "
                                  f"(member can also log in with phone {member.phone})")
    return redirect("members:detail", pk=pk)


@login_required
def qr_image(request, pk):
    member = get_object_or_404(Member, pk=pk)
    if not (request.user.is_gym_staff or getattr(request.user, "member_profile", None) == member):
        return HttpResponse(status=403)
    img = qrcode.make(str(member.qr_token), box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return HttpResponse(buf.getvalue(), content_type="image/png")


@role_required(*STAFF)
def id_card(request, pk):
    member = get_object_or_404(Member, pk=pk)
    resp = HttpResponse(id_card_pdf(member), content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{member.member_id}-card.pdf"'
    return resp


@role_required(*FRONT_DESK)
def import_members(request):
    form = ImportForm(request.POST or None, request.FILES or None)
    result = None
    if request.method == "POST" and form.is_valid():
        result = {"created": 0, "skipped": []}
        try:
            wb = load_workbook(form.cleaned_data["file"], data_only=True, read_only=True)
        except Exception:
            messages.error(request, "Could not read that file. Please upload an .xlsx Excel file.")
            return redirect("members:import")
        ws = wb.active
        rows = ws.iter_rows(values_only=True)
        headers = [str(h or "").strip().lower() for h in next(rows, [])]

        def col(row, *names):
            for n in names:
                if n in headers:
                    v = row[headers.index(n)]
                    return v if v is not None else ""
            return ""

        for i, row in enumerate(rows, start=2):
            name = str(col(row, "name", "full name", "full_name")).strip()
            phone = str(col(row, "phone", "mobile", "contact")).strip().replace(".0", "")[-10:]
            if not name or not phone:
                continue
            if Member.objects.filter(phone=phone, full_name__iexact=name).exists():
                result["skipped"].append(f"Row {i}: {name} already exists")
                continue
            g = str(col(row, "gender", "sex")).strip().upper()[:1]
            m = Member(full_name=name, phone=phone, gender=g if g in "MFO" and g else "M",
                       email=str(col(row, "email")).strip(), branch=form.cleaned_data["branch"],
                       tole=str(col(row, "address", "tole")).strip()[:80])
            for field, names in (("dob", ("dob", "date of birth")), ("joined_date", ("joined", "joined date"))):
                v = col(row, *names)
                if hasattr(v, "year"):
                    setattr(m, field, v.date() if hasattr(v, "date") else v)
            try:
                m.full_clean(exclude=["member_id", "branch", "qr_token"])
                m.save()
                result["created"] += 1
            except Exception as exc:
                result["skipped"].append(f"Row {i}: {name} - {exc}")
        log_activity(request.user, "import", detail=f"{result['created']} members")
        messages.success(request, f"Imported {result['created']} members.")
    return render(request, "members/import.html", {"form": form, "result": result})


# ---------------- Member portal ----------------
@login_required
def portal(request):
    member = getattr(request.user, "member_profile", None)
    if member is None:
        if request.user.is_gym_staff:
            return redirect("reports:dashboard")
        messages.error(request, "No member profile linked to this login.")
        return redirect("accounts:logout")
    member.refresh_status()
    measurements = list(member.measurements.order_by("date"))
    today = timezone.localdate()
    dates = set(member.attendance.filter(date__gte=today - timedelta(days=365)).values_list("date", flat=True))
    streak, d = 0, today
    if d not in dates:
        d -= timedelta(days=1)
    while d in dates:
        streak += 1
        d -= timedelta(days=1)
    return render(request, "members/portal.html", {
        "m": member,
        "payments": member.payments.filter(is_deleted=False)[:10],
        "subs": member.subscriptions.select_related("plan")[:5],
        "streak": streak,
        "visits_month": member.attendance.filter(date__gte=today.replace(day=1)).count(),
        "chart_json": json.dumps({"labels": [bs_str(x.date) for x in measurements],
                                  "weight": [float(x.weight) for x in measurements]}),
        "attendance_json": json.dumps([x.isoformat() for x in dates]),
        "latest": measurements[-1] if measurements else None,
        "wod": _training_context(member)["wod"],
        "badges": _badges(member),
    })


def _badges(member):
    from gymsettings.models import GymSettings

    if not GymSettings.load().feature_challenges:
        return []
    from challenges.models import member_badges

    return member_badges(member)


@login_required
def portal_training(request):
    member = getattr(request.user, "member_profile", None)
    if member is None:
        return redirect("workouts:index")
    ctx = _training_context(member)
    days = list(ctx["member_workout"].plan.days.prefetch_related("items__exercise")) if ctx["member_workout"] else []
    meals = []
    if ctx["member_diet"]:
        from workouts.models import DietItem

        items = list(ctx["member_diet"].diet.items.select_related("food"))
        for key, label in DietItem.MEALS:
            rows = [i for i in items if i.meal == key]
            if rows:
                meals.append({"label": label, "rows": rows, "kcal": sum(r.calories for r in rows)})
    return render(request, "members/portal_training.html", {"m": member, "days": days, "meals": meals, **ctx})


def _device_messages(request, person, results):
    """Shared by members and staff: report a Send to door device attempt."""
    bid = person.biometric_id
    if not results:
        messages.warning(request, f"Device user ID {bid} saved, but no active door device is set up "
                                  "(Settings → Biometric devices).")
        return
    for dev, err in results:
        if err:
            messages.error(request, f"Could not reach {dev.name} at {dev.ip}:{dev.port} - {err}")
        else:
            messages.success(request, f"Sent to {dev.name} as user ID {bid}. Now on the device: Menu → User Mgt → "
                                      f"All Users → ID {bid} → Edit → Fingerprint (or Face) and enrol.")


@role_required("manager", "receptionist")
def send_to_device(request, pk):
    member = get_object_or_404(Member, pk=pk)
    if request.method == "POST":
        from attendance.biometric import send_to_devices

        member.refresh_status()
        _device_messages(request, member, send_to_devices(member))
        log_activity(request.user, "sent to door device", member, f"ID {member.biometric_id}")
    return redirect("members:detail", pk=pk)
