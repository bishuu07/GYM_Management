import json
from datetime import date, timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.functions import ExtractHour
from django.http import JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.utils import STAFF, role_required
from branches.middleware import default_branch, for_branch
from gymsettings.nepal import bs_str
from members.models import Member, normalize_card
from reports.exporting import export_response

from .models import Attendance


def _find_member(request, value):
    value = (value or "").strip()
    if not value:
        return None
    qs = for_branch(Member.objects.all(), request)
    try:
        import uuid

        return qs.filter(qr_token=uuid.UUID(value)).first()
    except ValueError:
        pass
    card = normalize_card(value)  # USB RFID reader at the kiosk types the card number + Enter
    return (qs.filter(member_id__iexact=value).first()
            or (card and qs.filter(card_number=card).first())
            or qs.filter(phone=value[-10:]).first())


def _member_payload(m):
    return {
        "id": m.pk, "member_id": m.member_id, "name": m.full_name,
        "photo": m.photo.url if m.photo else "", "plan": m.current_subscription.plan.name if m.current_subscription else "",
        "days_left": m.days_left, "expiry": bs_str(m.expiry_date), "status": m.get_status_display(),
        "due": str(m.total_due),
    }


@role_required(*STAFF)
def kiosk(request):
    today = timezone.localdate()
    inside = for_branch(Attendance.objects.filter(date=today, check_out__isnull=True), request).count()
    recent = for_branch(Attendance.objects.filter(date=today), request).select_related("member")[:12]
    return render(request, "attendance/kiosk.html", {"inside": inside, "recent": recent})


@role_required(*STAFF)
def search(request):
    q = request.GET.get("q", "").strip()
    if len(q) < 2:
        return JsonResponse({"results": []})
    qs = for_branch(Member.objects.filter(Q(full_name__icontains=q) | Q(phone__icontains=q)
                                          | Q(member_id__icontains=q)), request)[:8]
    return JsonResponse({"results": [{"id": m.pk, "text": f"{m.full_name} ({m.member_id}) {m.phone}",
                                      "photo": m.photo.url if m.photo else ""} for m in qs]})


@role_required(*STAFF)
@require_POST
def check_in(request):
    """Accepts member pk, member ID, phone or QR token. Returns JSON for the kiosk animation."""
    method = request.POST.get("method", "manual")
    m = None
    if request.POST.get("member"):
        m = for_branch(Member.objects.all(), request).filter(pk=request.POST["member"]).first()
    if m is None:
        m = _find_member(request, request.POST.get("code"))
        if m is not None and m.card_number and normalize_card(request.POST.get("code")) == m.card_number:
            method = "card"
    if m is None:
        return JsonResponse({"ok": False, "result": "notfound", "message": "Member not found"}, status=404)

    today = timezone.localdate()
    open_visit = Attendance.objects.filter(member=m, date=today, check_out__isnull=True).first()
    if open_visit:
        open_visit.check_out = timezone.now()
        open_visit.save(update_fields=["check_out"])
        return JsonResponse({"ok": True, "result": "checkout", "message": f"Goodbye {m.full_name.split()[0]}! "
                             f"Workout: {open_visit.duration_minutes} min", "member": _member_payload(m)})

    if not m.can_check_in():
        reason = {"frozen": "Membership is frozen", "pending": "No active plan", "left": "Member has left"}.get(
            m.status, "Membership expired")
        return JsonResponse({"ok": False, "result": "blocked", "message": reason, "member": _member_payload(m)})

    Attendance.objects.create(member=m, branch=default_branch(request) or m.branch, method=method)
    msg = f"Welcome {m.full_name.split()[0]}!"
    if m.days_left is not None and m.days_left < 0:
        msg += " (Grace period - please renew)"
    return JsonResponse({"ok": True, "result": "checkin", "message": msg, "member": _member_payload(m)})


@role_required(*STAFF)
def attendance_list(request):
    try:
        day = date.fromisoformat(request.GET.get("date", ""))
    except ValueError:
        day = timezone.localdate()
    qs = for_branch(Attendance.objects.filter(date=day), request).select_related("member")
    if request.GET.get("export"):
        rows = [[a.member.member_id, a.member.full_name, bs_str(a.date),
                 timezone.localtime(a.check_in).strftime("%H:%M"),
                 timezone.localtime(a.check_out).strftime("%H:%M") if a.check_out else "", a.get_method_display()]
                for a in qs]
        return export_response(request.GET["export"], f"attendance-{day}",
                               ["ID", "Name", "Date (BS)", "In", "Out", "Method"], rows, f"Attendance {day}")
    page = Paginator(qs, 50).get_page(request.GET.get("page"))

    since = timezone.now() - timedelta(days=30)
    hours = (for_branch(Attendance.objects.filter(check_in__gte=since), request)
             .annotate(h=ExtractHour("check_in")).values("h").annotate(n=Count("id")).order_by("h"))
    hour_map = {r["h"]: r["n"] for r in hours}
    peak = {"labels": [f"{h}:00" for h in range(4, 23)], "data": [hour_map.get(h, 0) for h in range(4, 23)]}
    return render(request, "attendance/list.html", {
        "page": page, "day": day, "prev": day - timedelta(days=1), "next": day + timedelta(days=1),
        "inside": qs.filter(check_out__isnull=True).count(), "peak_json": json.dumps(peak),
        "querystring": f"date={day.isoformat()}",
    })


@role_required(*STAFF)
def checkout_all(request):
    if request.method == "POST":
        n = for_branch(Attendance.objects.filter(check_out__isnull=True), request).update(check_out=timezone.now())
        messages.success(request, f"Checked out {n} member(s).")
    from django.shortcuts import redirect

    return redirect("attendance:list")


@role_required(*STAFF)
def live_count(request):
    today = timezone.localdate()
    return JsonResponse({"inside": for_branch(Attendance.objects.filter(date=today, check_out__isnull=True),
                                              request).count()})


@require_POST
@role_required("manager", "receptionist")
def enroll_start(request, kind, pk):
    """Tell the door device to start fingerprint enrolment for a member / staff. JSON for the enrol popup."""
    from django.shortcuts import get_object_or_404

    from accounts.utils import log_activity
    from trainers.models import Staff

    from .biometric import start_enroll
    from .models import EnrollJob

    if kind == "staff":
        if not request.user.has_role("manager"):
            return JsonResponse({"error": "Only a manager can enrol staff."}, status=403)
        person = get_object_or_404(Staff, pk=pk)
    else:
        person = get_object_or_404(Member, pk=pk)
        if not person.subscriptions.exclude(status="cancelled").exists():
            return JsonResponse({"error": "Give this member a plan first (Renew / add plan on their profile), "
                                          "then register the fingerprint."}, status=400)
        person.refresh_status()
    try:
        finger = int(request.POST.get("finger", 6))
    except ValueError:
        finger = 6
    if finger not in dict(EnrollJob.FINGERS):
        finger = 6
    try:
        job = start_enroll(person, finger)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    log_activity(request.user, "fingerprint enrol", person, f"device ID {person.biometric_id}")
    return JsonResponse(_job_json(job))


@role_required("manager", "receptionist")
def enroll_status(request, pk):
    from django.shortcuts import get_object_or_404

    from .models import EnrollJob

    job = get_object_or_404(EnrollJob.objects.select_related("device"), pk=pk)
    if job.is_stale:
        job.status, job.message = EnrollJob.FAILED, "The device stopped answering. Try again."
        job.save(update_fields=["status", "message"])
    return JsonResponse(_job_json(job))


def _job_json(job):
    return {"job": job.pk, "status": job.status, "message": job.message, "device": job.device.name,
            "user_id": job.person.biometric_id, "finger": job.get_finger_display(),
            "status_url": reverse("attendance:enroll_status", args=[job.pk])}
