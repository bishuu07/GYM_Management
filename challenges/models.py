from datetime import date, timedelta

from django.db import models
from django.db.models import Count
from django.utils import timezone


class Challenge(models.Model):
    METRICS = [("checkins", "Most check-ins"), ("streak", "Longest daily streak"),
               ("weight_loss", "Most weight lost (kg)"), ("classes", "Most classes attended")]
    title = models.CharField(max_length=100)
    description = models.CharField(max_length=250, blank=True)
    metric = models.CharField(max_length=12, choices=METRICS, default="checkins")
    start_date = models.DateField(default=date.today)
    end_date = models.DateField()
    target = models.PositiveIntegerField(null=True, blank=True, help_text="Optional goal, e.g. 20 check-ins")
    prize = models.CharField(max_length=120, blank=True, help_text="e.g. Free protein shake, 1 month free")
    icon = models.CharField(max_length=40, default="bi-trophy", help_text="Bootstrap icon class")
    open_to_all = models.BooleanField(default=False, help_text="Rank every member automatically (no need to join)")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-start_date"]

    def __str__(self):
        return self.title

    @property
    def status(self):
        today = timezone.localdate()
        if today < self.start_date:
            return "upcoming"
        return "finished" if today > self.end_date else "live"

    def participants(self):
        from members.models import Member

        qs = Member.objects.exclude(status=Member.LEFT)
        if not self.open_to_all:
            qs = qs.filter(challenge_entries__challenge=self)
        return qs

    def leaderboard(self, limit=None):
        members = list(self.participants())
        end = min(self.end_date, timezone.localdate())
        rows = [{"member": m, "score": score(m, self.metric, self.start_date, end)} for m in members]
        rows = sorted(rows, key=lambda r: -r["score"])
        for i, r in enumerate(rows, start=1):
            r["rank"] = i
            r["done"] = bool(self.target and r["score"] >= self.target)
        return rows[:limit] if limit else rows


class ChallengeEntry(models.Model):
    challenge = models.ForeignKey(Challenge, on_delete=models.CASCADE, related_name="entries")
    member = models.ForeignKey("members.Member", on_delete=models.CASCADE, related_name="challenge_entries")
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["challenge", "member"], name="one_entry_per_challenge")]


def longest_streak(dates):
    best = cur = 0
    prev = None
    for d in sorted(set(dates)):
        cur = cur + 1 if prev and d - prev == timedelta(days=1) else 1
        best = max(best, cur)
        prev = d
    return best


def score(member, metric, start, end):
    if metric == "checkins":
        return member.attendance.filter(date__range=(start, end)).count()
    if metric == "streak":
        return longest_streak(member.attendance.filter(date__range=(start, end)).values_list("date", flat=True))
    if metric == "classes":
        return member.class_bookings.filter(date__range=(start, end), status="attended").count()
    if metric == "weight_loss":
        ms = list(member.measurements.filter(date__lte=end).order_by("date"))
        before = [m for m in ms if m.date <= start] or ms[:1]
        if not ms or not before:
            return 0
        return round(max(0.0, float(before[-1].weight) - float(ms[-1].weight)), 1)
    return 0


def monthly_leaderboard(qs, start, end, limit=10):
    return (qs.filter(attendance__date__range=(start, end)).annotate(visits=Count("attendance"))
            .order_by("-visits")[:limit])


BADGES = [
    # key, name, icon, text, test(member, stats)
    ("first", "First step", "bi-door-open", "First check-in", lambda s: s["visits"] >= 1),
    ("ten", "Regular", "bi-fire", "10 visits", lambda s: s["visits"] >= 10),
    ("fifty", "Gym rat", "bi-lightning-charge", "50 visits", lambda s: s["visits"] >= 50),
    ("hundred", "Centurion", "bi-gem", "100 visits", lambda s: s["visits"] >= 100),
    ("streak7", "7-day streak", "bi-calendar-check", "Trained 7 days in a row", lambda s: s["streak"] >= 7),
    ("streak30", "Iron will", "bi-shield-check", "30-day streak", lambda s: s["streak"] >= 30),
    ("early", "Early bird", "bi-sunrise", "10 check-ins before 7 AM", lambda s: s["early"] >= 10),
    ("loyal", "Loyal", "bi-heart", "Member for 1 year", lambda s: s["days_member"] >= 365),
    ("cut", "Shredder", "bi-graph-down-arrow", "Lost 5 kg", lambda s: s["lost"] >= 5),
    ("classy", "Class act", "bi-people", "Attended 10 classes", lambda s: s["classes"] >= 10),
    ("champ", "Champion", "bi-trophy", "Won a challenge", lambda s: s["wins"] >= 1),
]


def member_badges(member):
    from django.db.models.functions import ExtractHour

    dates = list(member.attendance.values_list("date", flat=True))
    ms = list(member.measurements.order_by("date").values_list("weight", flat=True))
    wins = 0
    for ch in Challenge.objects.filter(end_date__lt=timezone.localdate(), is_active=True):
        top = ch.leaderboard(limit=1)
        if top and top[0]["member"].pk == member.pk and top[0]["score"] > 0:
            wins += 1
    stats = {
        "visits": len(dates), "streak": longest_streak(dates),
        "early": member.attendance.annotate(h=ExtractHour("check_in")).filter(h__lt=7).count(),
        "days_member": (timezone.localdate() - member.joined_date).days,
        "lost": float(ms[0] - ms[-1]) if len(ms) > 1 else 0,
        "classes": member.class_bookings.filter(status="attended").count(),
        "wins": wins,
    }
    return [{"key": k, "name": n, "icon": i, "text": t} for k, n, i, t, test in BADGES if test(stats)]
