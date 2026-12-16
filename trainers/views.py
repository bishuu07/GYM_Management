import io
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from reportlab.lib.pagesizes import A5
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from accounts.utils import STAFF, log_activity, role_required
from branches.middleware import for_branch
from gymsettings.models import GymSettings
from gymsettings.nepal import amount_in_words, bs_str, npr, to_bs, BS_MONTHS
from plans.models import Subscription

from .models import SalaryPayment, Staff, StaffAttendance


class StaffForm(forms.ModelForm):
    class Meta:
        model = Staff
        fields = ["name", "photo", "phone", "email", "role", "branch", "user", "specialization", "certificates",
                  "bio", "salary", "pt_commission_percent", "shift", "join_date", "show_on_website", "is_active",
                  "biometric_id"]
        widgets = {"join_date": forms.DateInput(attrs={"type": "date"}),
                   "certificates": forms.Textarea(attrs={"rows": 2}), "bio": forms.Textarea(attrs={"rows": 2})}

    def clean_biometric_id(self):
        from members.models import Member

        bid = self.cleaned_data.get("biometric_id")
        if bid and Member.all_objects.filter(biometric_id=bid).exists():
            raise forms.ValidationError("This device user ID belongs to a member.")
        return bid


class SalaryForm(forms.ModelForm):
    class Meta:
        model = SalaryPayment
        fields = ["month_label", "basic", "commission", "bonus", "advance_deduction", "paid_on", "remarks"]
        widgets = {"paid_on": forms.DateInput(attrs={"type": "date"})}


def pt_commission(staff, start=None, end=None):
    """Commission on personal-training plans sold to this trainer's members."""
    subs = Subscription.objects.filter(member__trainer=staff, plan__includes_pt=True).exclude(status="cancelled")
    if start and end:
        subs = subs.filter(start_date__range=(start, end))
    total = subs.aggregate(s=Sum("price"))["s"] or Decimal(0)
    return (total * staff.pt_commission_percent / 100).quantize(Decimal("0.01"))


@role_required(*STAFF)
def staff_list(request):
    staff = for_branch(Staff.objects.all(), request)
    today = timezone.localdate()
    present = set(StaffAttendance.objects.filter(date=today).values_list("staff_id", flat=True))
    return render(request, "trainers/list.html", {"staff": staff, "present": present})


@role_required("manager")
def staff_form(request, pk=None):
    obj = get_object_or_404(Staff, pk=pk) if pk else None
    form = StaffForm(request.POST or None, request.FILES or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        s = form.save()
        if "is_active" in form.changed_data or "name" in form.changed_data:
            from attendance.biometric import queue_push

            queue_push(s)  # left staff -> door shut; returned -> open
        log_activity(request.user, "updated" if pk else "created", s)
        messages.success(request, "Staff saved.")
        return redirect("trainers:detail", pk=s.pk)
    return render(request, "accounts/form.html", {"form": form, "title": "Staff / trainer", "multipart": True})


@role_required(*STAFF)
def staff_detail(request, pk):
    s = get_object_or_404(Staff, pk=pk)
    bs = to_bs(timezone.localdate())
    month_label = f"{bs.year} {BS_MONTHS[bs.month - 1]}" if bs else ""
    from gymsettings.nepal import bs_month_range

    start, end = bs_month_range(bs.year, bs.month) if bs else (None, None)
    commission = pt_commission(s, start, end)
    form = SalaryForm(initial={"month_label": month_label, "basic": s.salary, "commission": commission,
                               "paid_on": timezone.localdate()})
    return render(request, "trainers/detail.html", {
        "s": s, "salaries": s.salaries.all()[:12], "form": form, "commission": commission,
        "pt_members": s.pt_members.all(), "attendance": s.attendance.all()[:15],
        "can_pay": request.user.has_role("manager", "accountant"),
    })


@role_required("manager", "accountant")
def salary_add(request, pk):
    s = get_object_or_404(Staff, pk=pk)
    form = SalaryForm(request.POST)
    if form.is_valid():
        sp = form.save(commit=False)
        sp.staff = s
        sp.save()
        from expenses.models import Expense

        Expense.objects.create(branch=s.branch, category="salary", amount=sp.net, date=sp.paid_on,
                               description=f"Salary {s.name} {sp.month_label}", created_by=request.user)
        log_activity(request.user, "salary", s, sp.month_label)
        messages.success(request, f"Salary recorded (net {sp.net}) and added to expenses.")
    else:
        messages.error(request, "Please check the salary form.")
    return redirect("trainers:detail", pk=pk)


@role_required("manager", "accountant")
def payslip(request, pk):
    sp = get_object_or_404(SalaryPayment.objects.select_related("staff"), pk=pk)
    gym = GymSettings.load()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A5)
    W, H = A5
    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(W / 2, H - 20 * mm, gym.name)
    c.setFont("Helvetica", 9)
    c.drawCentredString(W / 2, H - 26 * mm, gym.address)
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(W / 2, H - 36 * mm, f"PAYSLIP - {sp.month_label}")
    c.setFont("Helvetica", 10)
    y = H - 50 * mm
    for label, val in [("Name", sp.staff.name), ("Role", sp.staff.get_role_display()),
                       ("Paid on", f"{bs_str(sp.paid_on)} BS")]:
        c.drawString(15 * mm, y, f"{label}: {val}")
        y -= 6 * mm
    y -= 4 * mm
    for label, val in [("Basic salary", sp.basic), ("PT commission", sp.commission), ("Bonus", sp.bonus),
                       ("Advance deduction", -sp.advance_deduction)]:
        c.drawString(15 * mm, y, label)
        c.drawRightString(W - 15 * mm, y, npr(val, gym.currency_symbol, True))
        y -= 6 * mm
    c.line(15 * mm, y + 3 * mm, W - 15 * mm, y + 3 * mm)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(15 * mm, y - 3 * mm, "Net pay")
    c.drawRightString(W - 15 * mm, y - 3 * mm, npr(sp.net, gym.currency_symbol, True))
    c.setFont("Helvetica", 8)
    c.drawString(15 * mm, y - 10 * mm, amount_in_words(sp.net))
    c.drawString(15 * mm, 20 * mm, "Employee signature ____________")
    c.drawRightString(W - 15 * mm, 20 * mm, "Authorised ____________")
    c.showPage()
    c.save()
    resp = HttpResponse(buf.getvalue(), content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="payslip-{sp.pk}.pdf"'
    return resp


@role_required(*STAFF)
def staff_checkin(request, pk):
    s = get_object_or_404(Staff, pk=pk)
    if request.method == "POST":
        today = timezone.localdate()
        open_rec = StaffAttendance.objects.filter(staff=s, date=today, check_out__isnull=True).first()
        if open_rec:
            open_rec.check_out = timezone.now()
            open_rec.save(update_fields=["check_out"])
            messages.success(request, f"{s.name} checked out.")
        else:
            StaffAttendance.objects.create(staff=s)
            messages.success(request, f"{s.name} checked in.")
    return redirect("trainers:list")


@role_required("manager")
def send_to_device(request, pk):
    s = get_object_or_404(Staff, pk=pk)
    if request.method == "POST":
        from attendance.biometric import send_to_devices
        from members.views import _device_messages

        _device_messages(request, s, send_to_devices(s))
        log_activity(request.user, "sent to door device", s, f"ID {s.biometric_id}")
    return redirect("trainers:detail", pk=pk)
