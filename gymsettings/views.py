import shutil
import sqlite3
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.db import connection
from django.http import FileResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.models import User
from accounts.utils import log_activity, role_required

from .forms import BrandingForm, FirstBranchForm, FirstPlanForm, GymInfoForm, OwnerForm, SettingsForm
from .management.commands.backup_db import make_backup
from .models import GymSettings

STEPS = ["Gym info", "Logo & colours", "Branch & first plan", "Owner account"]


def wizard(request):
    gym = GymSettings.load()
    if gym.setup_complete:
        return redirect("reports:dashboard")
    step = int(request.session.get("wizard_step", 1))
    if request.GET.get("back") and step > 1:
        step -= 1
        request.session["wizard_step"] = step
        return redirect("gymsettings:wizard")

    forms_ctx = {}
    if step == 1:
        form = GymInfoForm(request.POST or None, instance=gym)
    elif step == 2:
        form = BrandingForm(request.POST or None, request.FILES or None, instance=gym)
    elif step == 3:
        from branches.models import Branch

        branch = Branch.objects.first()
        form = FirstBranchForm(request.POST or None, instance=branch, prefix="b",
                               initial={"name": "Main Branch", "code": "GYM"})
        forms_ctx["plan_form"] = FirstPlanForm(request.POST or None, prefix="p",
                                               initial={"name": "Monthly Gym", "duration_value": 1, "price": 2500})
    else:
        form = OwnerForm(request.POST or None)

    if request.method == "POST":
        valid = form.is_valid() and all(f.is_valid() for f in forms_ctx.values())
        if valid:
            obj = form.save()
            if step == 3:
                from plans.models import Plan

                if not Plan.objects.exists():
                    forms_ctx["plan_form"].save()
            if step == 4:
                obj.role = User.OWNER
                obj.is_staff = obj.is_superuser = True
                obj.save()
                gym.refresh_from_db()
                gym.setup_complete = True
                gym.save()
                request.session.pop("wizard_step", None)
                login(request, obj, backend="accounts.backends.UsernameEmailPhoneBackend")
                messages.success(request, f"Welcome! {gym.name} is ready.")
                return redirect("reports:dashboard")
            request.session["wizard_step"] = step + 1
            return redirect("gymsettings:wizard")

    return render(request, "gymsettings/wizard.html", {
        "form": form, "step": step, "steps": STEPS, "progress": int((step - 1) / len(STEPS) * 100), **forms_ctx,
    })


@role_required()
def settings_view(request):
    gym = GymSettings.load()
    form = SettingsForm(request.POST or None, request.FILES or None, instance=gym)
    if request.method == "POST" and form.is_valid():
        form.save()
        log_activity(request.user, "updated", gym, "Gym settings")
        messages.success(request, "Settings saved.")
        return redirect("gymsettings:settings")
    return render(request, "gymsettings/settings.html", {"form": form})


@role_required()
def backup_page(request):
    backups = sorted(settings.BACKUP_DIR.glob("db_*.sqlite3"), reverse=True) if settings.BACKUP_DIR.exists() else []
    return render(request, "gymsettings/backup.html", {"backups": backups[:15]})


@role_required()
def backup_download(request):
    path = make_backup()
    log_activity(request.user, "backup", detail=str(path.name))
    return FileResponse(open(path, "rb"), as_attachment=True, filename=path.name)


@role_required()
def backup_restore(request):
    if request.method != "POST" or not request.FILES.get("file"):
        return redirect("gymsettings:backup")
    upload = request.FILES["file"]
    tmp = Path(tempfile.mkdtemp()) / "restore.sqlite3"
    with open(tmp, "wb") as fh:
        for chunk in upload.chunks():
            fh.write(chunk)
    try:  # make sure it is a real database from this app
        con = sqlite3.connect(tmp)
        con.execute("SELECT count(*) FROM members_member").fetchone()
        con.close()
    except sqlite3.DatabaseError:
        messages.error(request, "That file is not a valid backup of this system.")
        return redirect("gymsettings:backup")
    make_backup()  # safety copy of the current data first
    db_file = connection.settings_dict["NAME"]
    connection.close()
    shutil.copy(tmp, db_file)
    from django.core.cache import cache

    cache.clear()
    messages.success(request, f"Backup restored at {timezone.localtime():%H:%M}. Please log in again.")
    return redirect("accounts:login")


@role_required()
def devices(request):
    from django import forms as dj_forms

    from attendance.biometric import push_access, sync_device
    from attendance.models import BiometricDevice

    class DeviceForm(dj_forms.ModelForm):
        class Meta:
            model = BiometricDevice
            fields = ["name", "branch", "ip", "port", "password", "is_active"]

    form = DeviceForm(request.POST or None)
    if request.method == "POST":
        if request.POST.get("sync"):
            dev = BiometricDevice.objects.get(pk=request.POST["sync"])
            try:
                ins, outs, unknown = sync_device(dev)
                on, off, added = push_access(dev)
                messages.success(request, f"{dev.name}: {ins} check-ins, {outs} check-outs. Door: {on} enabled, "
                                 f"{off} blocked, {added} cards added."
                                 + (f" Unknown device IDs: {', '.join(unknown)}" if unknown else ""))
            except Exception as exc:
                messages.error(request, f"Could not reach {dev.name} at {dev.ip}:{dev.port} - {exc}")
            return redirect("gymsettings:devices")
        if form.is_valid():
            form.save()
            messages.success(request, "Device added.")
            return redirect("gymsettings:devices")
    from members.models import Member

    return render(request, "gymsettings/devices.html", {
        "devices": BiometricDevice.objects.all(), "form": form,
        "enrolled": Member.objects.exclude(biometric_id=None).count(),
    })


def bs_calendar(request):
    """JSON for the Nepali (BS) date picker. ?ad=YYYY-MM-DD -> its BS date; ?year=&month= -> that BS month grid."""
    import datetime

    import nepali_datetime
    from django.http import JsonResponse

    from .nepal import BS_MONTHS, bs_month_range, nepali_digits

    try:
        if request.GET.get("ad"):
            ad = datetime.date.fromisoformat(request.GET["ad"])
            bs = nepali_datetime.date.from_datetime_date(ad)
            return JsonResponse({"year": bs.year, "month": bs.month, "day": bs.day,
                                 "text": f"{bs.day} {BS_MONTHS[bs.month - 1]} {bs.year}",
                                 "text_ne": nepali_digits(bs.strftime("%Y-%m-%d"))})
        year, month = int(request.GET["year"]), int(request.GET["month"])
        if month < 1:
            year, month = year - 1, 12
        if month > 12:
            year, month = year + 1, 1
        start, end = bs_month_range(year, month)
    except (KeyError, ValueError, OverflowError):
        return JsonResponse({"error": "bad date"}, status=400)
    days = [(start + datetime.timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
    return JsonResponse({"year": year, "month": month, "name": BS_MONTHS[month - 1], "days": days,
                         # JS weekday: 0=Sunday (Nepali calendars start on Sunday)
                         "first_weekday": (start.weekday() + 1) % 7})
