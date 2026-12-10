from datetime import timedelta

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.utils import STAFF, log_activity, role_required
from branches.middleware import for_branch
from gymsettings.nepal import BS_MONTHS, bs_month_range, to_bs
from members.models import Member
from notifications.services import notify_member

from .models import BADGES, Challenge, ChallengeEntry, member_badges, monthly_leaderboard


class ChallengeForm(forms.ModelForm):
    notify = forms.BooleanField(required=False, label="Notify active members (SMS/email)")

    class Meta:
        model = Challenge
        fields = ["title", "description", "metric", "start_date", "end_date", "target", "prize", "icon",
                  "open_to_all", "is_active"]
        widgets = {"start_date": forms.DateInput(attrs={"type": "date"}), "end_date": forms.DateInput(attrs={"type": "date"})}


@role_required(*STAFF)
def board(request):
    bs = to_bs(timezone.localdate())
    start, end = bs_month_range(bs.year, bs.month)
    members = for_branch(Member.objects.exclude(status=Member.LEFT), request)
    return render(request, "challenges/board.html", {
        "month": f"{BS_MONTHS[bs.month - 1]} {bs.year}",
        "top": monthly_leaderboard(members, start, end, 10),
        "challenges": [(c, c.leaderboard(limit=5)) for c in Challenge.objects.filter(is_active=True)[:6]],
        "badges": BADGES,
    })


@role_required("manager", "trainer")
def challenge_form(request, pk=None):
    obj = get_object_or_404(Challenge, pk=pk) if pk else None
    form = ChallengeForm(request.POST or None, instance=obj,
                         initial={"end_date": timezone.localdate() + timedelta(days=30)})
    if request.method == "POST" and form.is_valid():
        c = form.save()
        log_activity(request.user, "updated" if pk else "created", c)
        if form.cleaned_data.get("notify"):
            for m in Member.objects.filter(status=Member.ACTIVE):
                notify_member(m, "challenge", challenge=c.title)
        messages.success(request, "Challenge saved.")
        return redirect("challenges:detail", pk=c.pk)
    return render(request, "accounts/form.html", {"form": form, "title": "Challenge"})


@role_required(*STAFF)
def detail(request, pk):
    c = get_object_or_404(Challenge, pk=pk)
    return render(request, "challenges/detail.html", {"c": c, "rows": c.leaderboard()})


@login_required
def portal(request):
    member = getattr(request.user, "member_profile", None)
    if member is None:
        return redirect("challenges:board")
    if request.method == "POST":
        c = get_object_or_404(Challenge, pk=request.POST.get("challenge"), is_active=True)
        if c.status != "finished":
            ChallengeEntry.objects.get_or_create(challenge=c, member=member)
            messages.success(request, f"You joined '{c.title}'. Let's go! 💪")
        return redirect("challenges:portal")
    bs = to_bs(timezone.localdate())
    start, end = bs_month_range(bs.year, bs.month)
    joined = set(member.challenge_entries.values_list("challenge_id", flat=True))
    items = []
    for c in Challenge.objects.filter(is_active=True).exclude(end_date__lt=timezone.localdate() - timedelta(days=30)):
        rows = c.leaderboard()
        mine = next((r for r in rows if r["member"].pk == member.pk), None)
        items.append({"c": c, "top": rows[:5], "mine": mine, "joined": c.pk in joined or c.open_to_all})
    earned = member_badges(member)
    earned_keys = {b["key"] for b in earned}
    return render(request, "challenges/portal.html", {
        "m": member, "items": items, "earned": earned,
        "locked": [b for b in BADGES if b[0] not in earned_keys],
        "month": f"{BS_MONTHS[bs.month - 1]} {bs.year}",
        "top": monthly_leaderboard(Member.objects.filter(branch=member.branch), start, end, 10),
    })
