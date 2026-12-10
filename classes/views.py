from datetime import date, timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.utils import STAFF, log_activity, role_required
from branches.middleware import default_branch, for_branch
from branches.models import Branch
from members.models import Member
from notifications.services import notify_member
from trainers.models import Staff

from .models import WEEKDAYS, Booking, BookingError, GymClass, book, cancel


class ClassForm(forms.ModelForm):
    weekdays = forms.MultipleChoiceField(choices=WEEKDAYS, widget=forms.SelectMultiple(attrs={"size": 7}), label="Days",
                                         help_text="Hold Ctrl to pick several days")

    class Meta:
        model = GymClass
        fields = ["name", "category", "trainer", "branch", "start_time", "end_time", "capacity", "room", "color",
                  "description", "members_only", "is_active"]
        widgets = {"start_time": forms.TimeInput(attrs={"type": "time"}), "end_time": forms.TimeInput(attrs={"type": "time"}),
                   "color": forms.TextInput(attrs={"type": "color", "class": "form-control form-control-color"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trainer"].queryset = Staff.objects.filter(is_active=True)
        self.fields["branch"].queryset = Branch.objects.filter(is_active=True)
        if self.instance.pk:
            self.fields["weekdays"].initial = [str(d) for d in self.instance.day_list]

    def clean(self):
        data = super().clean()
        if data.get("start_time") and data.get("end_time") and data["end_time"] <= data["start_time"]:
            raise forms.ValidationError("End time must be after start time.")
        return data

    def save(self, commit=True):
        self.instance.days = ",".join(sorted(self.cleaned_data["weekdays"]))
        return super().save(commit)


def _week(request):
    today = timezone.localdate()
    try:
        start = date.fromisoformat(request.GET.get("week", ""))
    except ValueError:
        start = today
    start -= timedelta(days=start.weekday())  # Monday
    return start, [start + timedelta(days=i) for i in range(7)]


def build_timetable(classes, days):
    """Rows = distinct start times, columns = days; each cell holds the classes that run then."""
    times = sorted({c.start_time for c in classes})
    rows = []
    for t in times:
        cells = []
        for d in days:
            cells.append([{"c": c, "left": c.spots_left(d), "date": d} for c in classes
                          if c.start_time == t and c.runs_on(d)])
        rows.append({"time": t, "cells": cells})
    return rows


@role_required(*STAFF)
def timetable(request):
    start, days = _week(request)
    classes = list(for_branch(GymClass.objects.filter(is_active=True), request).select_related("trainer"))
    return render(request, "classes/timetable.html", {
        "rows": build_timetable(classes, days), "days": days, "today": timezone.localdate(),
        "prev": start - timedelta(days=7), "next": start + timedelta(days=7),
        "all_classes": for_branch(GymClass.objects.all(), request),
    })


@role_required("manager")
def class_form(request, pk=None):
    obj = get_object_or_404(GymClass, pk=pk) if pk else None
    form = ClassForm(request.POST or None, instance=obj, initial={"branch": default_branch(request)})
    if request.method == "POST" and form.is_valid():
        c = form.save()
        log_activity(request.user, "updated" if pk else "created", c)
        messages.success(request, "Class saved.")
        return redirect("classes:timetable")
    return render(request, "accounts/form.html", {"form": form, "title": "Group class"})


@role_required(*STAFF)
def roster(request, pk, day):
    c = get_object_or_404(GymClass, pk=pk)
    d = date.fromisoformat(day)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "add":
            m = Member.objects.filter(pk=request.POST.get("member")).first()
            if m:
                try:
                    b = book(c, m, d)
                    notify_member(m, "class_booked", class_name=c.name, date=str(d))
                    messages.success(request, f"{m.full_name}: {b.get_status_display()}")
                except BookingError as e:
                    messages.error(request, str(e))
        else:
            b = get_object_or_404(Booking, pk=request.POST.get("booking"), gym_class=c)
            if action == "cancel":
                promoted = cancel(b)
                if promoted:
                    notify_member(promoted.member, "waitlist_promoted", class_name=c.name, date=str(d))
                    messages.info(request, f"{promoted.member.full_name} moved up from the waitlist.")
            elif action in ("attended", "no_show"):
                b.status = action
                b.save(update_fields=["status"])
        return redirect("classes:roster", pk=pk, day=day)
    bookings = c.bookings.filter(date=d).select_related("member").order_by("status", "created_at")
    return render(request, "classes/roster.html", {
        "c": c, "d": d, "bookings": bookings, "booked": c.booked_count(d), "left": c.spots_left(d),
        "members": for_branch(Member.objects.filter(status=Member.ACTIVE), request).order_by("full_name"),
    })


# ------------- member portal -------------
@login_required
def portal_classes(request):
    member = getattr(request.user, "member_profile", None)
    if member is None:
        return redirect("classes:timetable")
    if request.method == "POST":
        c = get_object_or_404(GymClass, pk=request.POST.get("class"))
        d = date.fromisoformat(request.POST.get("date"))
        if request.POST.get("action") == "cancel":
            b = Booking.objects.filter(gym_class=c, member=member, date=d).first()
            if b and b.status in ("booked", "waitlist"):
                promoted = cancel(b)
                if promoted:
                    notify_member(promoted.member, "waitlist_promoted", class_name=c.name, date=str(d))
                messages.success(request, "Booking cancelled.")
        else:
            try:
                b = book(c, member, d)
                if b.status == "booked":
                    notify_member(member, "class_booked", class_name=c.name, date=str(d))
                    messages.success(request, f"Booked: {c.name} on {d}.")
                else:
                    messages.info(request, f"Class is full - you're #{b.waitlist_position} on the waitlist.")
            except BookingError as e:
                messages.error(request, str(e))
        return redirect("classes:portal")
    start, days = _week(request)
    classes = list(GymClass.objects.filter(is_active=True, branch=member.branch).select_related("trainer"))
    mine = {(b.gym_class_id, b.date): b for b in member.class_bookings.filter(date__in=days)}
    rows = build_timetable(classes, days)
    for row in rows:
        for cell in row["cells"]:
            for item in cell:
                item["mine"] = mine.get((item["c"].pk, item["date"]))
    return render(request, "classes/portal.html", {
        "m": member, "rows": rows, "days": days, "today": timezone.localdate(),
        "prev": start - timedelta(days=7), "next": start + timedelta(days=7),
        "upcoming": member.class_bookings.filter(date__gte=timezone.localdate(), status__in=["booked", "waitlist"])
                                          .select_related("gym_class").order_by("date")[:10],
    })
