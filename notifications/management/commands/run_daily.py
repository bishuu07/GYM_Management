"""Daily job. Schedule with Windows Task Scheduler / cron:

    venv\\Scripts\\python.exe manage.py run_daily

Refreshes member statuses, sends expiry / birthday / we-miss-you messages,
creates staff alerts and makes a dated database backup.
"""
from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db.models import Max
from django.urls import reverse
from django.utils import timezone

from gymsettings.nepal import to_bs
from members.models import Member
from notifications.models import MessageLog
from notifications.services import notify_member, staff_alert


class Command(BaseCommand):
    help = "Run daily reminders, status refresh and backup"

    def add_arguments(self, parser):
        parser.add_argument("--no-backup", action="store_true")

    def handle(self, *args, **opts):
        today = timezone.localdate()
        members = Member.objects.exclude(status=Member.LEFT).select_related("branch")
        sent = 0
        for m in members:
            m.refresh_status()

            # expiry reminders
            d = m.days_left
            key = {7: "expiry_7", 3: "expiry_3", 0: "expiry_0"}.get(d)
            if key and not MessageLog.objects.filter(member=m, key=key, created_at__date=today).exists():
                notify_member(m, key)
                sent += 1

            # BS birthday
            if m.dob:
                bs_dob, bs_today = to_bs(m.dob), to_bs(today)
                if bs_dob and bs_today and (bs_dob.month, bs_dob.day) == (bs_today.month, bs_today.day):
                    if not MessageLog.objects.filter(member=m, key="birthday", created_at__date=today).exists():
                        notify_member(m, "birthday")
                        staff_alert(f"Birthday today: {m.full_name}", level="success",
                                    link=reverse("members:detail", args=[m.pk]))
                        sent += 1

        # Absent 7+ days (active members only, once per absence streak)
        week_ago = today - timedelta(days=7)
        absent = (Member.objects.filter(status=Member.ACTIVE)
                  .annotate(last=Max("attendance__date")).filter(last__lt=week_ago))
        for m in absent:
            if not MessageLog.objects.filter(member=m, key="absent", created_at__date__gt=m.last).exists():
                notify_member(m, "absent", days=(today - m.last).days)
                sent += 1

        expiring = Member.objects.filter(status=Member.ACTIVE,
                                         subscriptions__status="active",
                                         subscriptions__end_date__range=(today, today + timedelta(days=7))
                                         ).distinct().count()
        if expiring:
            staff_alert(f"{expiring} membership(s) expiring within 7 days", level="warning",
                        link=reverse("reports:report", args=["expiry"]))

        sent += self._festivals(today)

        from inventory.models import Equipment, LockerAssignment, Product

        due_eq = [e.name for e in Equipment.objects.filter(is_active=True) if e.maintenance_due]
        if due_eq:
            staff_alert(f"Maintenance due: {', '.join(due_eq[:5])}{'...' if len(due_eq) > 5 else ''}", level="warning",
                        link=reverse("inventory:equipment"))
        low = [p.name for p in Product.objects.filter(is_active=True) if p.is_low]
        if low:
            staff_alert(f"Low stock: {', '.join(low[:5])}", level="danger", link=reverse("inventory:shop"))
        ended = LockerAssignment.objects.filter(is_active=True, end_date__lt=today)
        for a in ended.select_related("locker", "member"):
            staff_alert(f"Locker #{a.locker.number} period ended ({a.member.full_name})", link=reverse("inventory:lockers"))
        ended.update(is_active=False)

        if not opts["no_backup"]:
            call_command("backup_db")
        self.stdout.write(self.style.SUCCESS(f"Daily job done. Messages sent: {sent}"))

    def _festivals(self, today):
        from notifications.models import Festival
        from plans.models import Coupon

        count = 0
        for f in Festival.objects.filter(date=today, sent=False):
            code = ""
            if f.offer_percent:
                code = "".join(ch for ch in f.name.upper() if ch.isalnum())[:12] + str(today.year)[-2:]
                Coupon.objects.get_or_create(code=code, defaults=dict(
                    name=f"{f.name} offer", discount_type="percent", value=f.offer_percent, valid_from=today,
                    valid_to=today + timedelta(days=f.offer_days)))
            if f.send_greeting:
                text = f.greeting or None
                if text and code:
                    text += f" Use code {code} for {f.offer_percent}% off!"
                for m in Member.objects.filter(status__in=[Member.ACTIVE, Member.EXPIRED, Member.FROZEN]):
                    notify_member(m, "festival", override_text=text, festival=f.name)
                    count += 1
            staff_alert(f"Happy {f.name}! Greetings sent" + (f", offer code {code}" if code else ""), level="success")
            f.sent = True
            f.save(update_fields=["sent"])
        return count
