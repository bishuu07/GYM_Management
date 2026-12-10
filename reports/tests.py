"""Core tests: fee calculation, expiry/status logic, freeze, invoices, check-in rules, Nepal helpers, and a page smoke test."""
import io
from datetime import timedelta
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from attendance.models import Attendance
from branches.models import Branch
from gymsettings import nepal
from gymsettings.models import GymSettings
from members.models import Freeze, Member
from payments.services import record_payment
from plans.models import Coupon, Plan, add_months
from plans.services import change_plan, create_subscription, renewal_start_date


class Base(TestCase):
    def setUp(self):
        gym = GymSettings.load()
        gym.setup_complete = True
        gym.admission_fee = 1000
        gym.vat_enabled = False
        gym.grace_days = 3
        gym.save()
        self.branch = Branch.objects.create(name="Main", code="KTM")
        self.plan = Plan.objects.create(name="Monthly", price=2500, duration_value=1, duration_unit="months")
        self.member = Member.objects.create(full_name="Ram Thapa", gender="M", phone="9841000000", branch=self.branch)
        self.today = timezone.localdate()


class NepalHelpersTest(TestCase):
    def test_npr_grouping(self):
        self.assertEqual(nepal.npr(150000), "Rs. 1,50,000")
        self.assertEqual(nepal.npr(12345678), "Rs. 1,23,45,678")
        self.assertEqual(nepal.npr(999), "Rs. 999")

    def test_amount_in_words(self):
        self.assertEqual(nepal.amount_in_words(150500), "Rupees One Lakh Fifty Thousand Five Hundred Only")
        self.assertEqual(nepal.amount_in_words(25), "Rupees Twenty Five Only")

    def test_bs_conversion_roundtrip(self):
        d = timezone.localdate()
        bs = nepal.to_bs(d)
        self.assertEqual(nepal.bs_to_ad(bs.year, bs.month, bs.day), d)

    def test_fiscal_year_starts_shrawan(self):
        label, start, end = nepal.fiscal_year()
        self.assertEqual(nepal.to_bs(start).month, 4)
        self.assertEqual(nepal.to_bs(start).day, 1)
        self.assertGreater(end, start)

    def test_nepali_digits(self):
        self.assertEqual(nepal.nepali_digits("123"), "१२३")


class SubscriptionTest(Base):
    def test_member_id_sequence(self):
        m2 = Member.objects.create(full_name="Sita", gender="F", phone="9841000001", branch=self.branch)
        self.assertEqual(self.member.member_id, "KTM-0001")
        self.assertEqual(m2.member_id, "KTM-0002")

    def test_first_subscription_charges_admission(self):
        sub = create_subscription(self.member, self.plan, self.today)
        self.assertEqual(sub.admission_fee, 1000)
        self.assertEqual(sub.final_amount, Decimal("3500"))
        self.assertEqual(sub.end_date, add_months(self.today, 1) - timedelta(days=1))

    def test_renewal_no_admission_and_continues_from_expiry(self):
        first = create_subscription(self.member, self.plan, self.today)
        start = renewal_start_date(self.member)
        self.assertEqual(start, first.end_date + timedelta(days=1))
        second = create_subscription(self.member, self.plan, start)
        self.assertEqual(second.admission_fee, 0)

    def test_vat_and_coupon(self):
        gym = GymSettings.load()
        gym.vat_enabled = True
        gym.save()
        c = Coupon.objects.create(code="DASHAIN", name="Dashain", discount_type="percent", value=10,
                                  valid_from=self.today, valid_to=self.today + timedelta(days=5))
        sub = create_subscription(self.member, self.plan, self.today, coupon=c)
        # 2500 + 1000 - 250 = 3250 ; VAT 13% = 422.50
        self.assertEqual(sub.discount, Decimal("250.00"))
        self.assertEqual(sub.vat_amount, Decimal("422.50"))
        self.assertEqual(sub.final_amount, Decimal("3672.50"))

    def test_due_and_payments(self):
        sub = create_subscription(self.member, self.plan, self.today)
        record_payment(self.member, 2000, subscription=sub, notify=False)
        self.assertEqual(sub.due, Decimal("1500"))
        record_payment(self.member, 500, subscription=sub, kind="refund", notify=False)
        self.assertEqual(sub.due, Decimal("2000"))

    def test_invoice_numbers_increment(self):
        sub = create_subscription(self.member, self.plan, self.today)
        p1 = record_payment(self.member, 100, subscription=sub, notify=False)
        p2 = record_payment(self.member, 100, subscription=sub, notify=False)
        self.assertTrue(p1.invoice_no.endswith("-0001"))
        self.assertTrue(p2.invoice_no.endswith("-0002"))

    def test_change_plan_credits_unused_value(self):
        sub = create_subscription(self.member, self.plan, self.today)
        record_payment(self.member, sub.final_amount, subscription=sub, notify=False)
        big = Plan.objects.create(name="Quarterly", price=6500, duration_value=3, duration_unit="months")
        new, credit = change_plan(self.member, big)
        self.assertGreater(credit, 0)
        self.assertLessEqual(credit, Decimal("2500"))
        self.assertEqual(new.discount, credit)
        self.member.refresh_status()
        self.assertEqual(self.member.current_subscription, new)


class StatusTest(Base):
    def test_status_lifecycle(self):
        self.assertEqual(self.member.refresh_status(), Member.PENDING)
        create_subscription(self.member, self.plan, self.today)
        self.assertEqual(self.member.refresh_status(), Member.ACTIVE)
        sub = self.member.current_subscription
        sub.end_date = self.today - timedelta(days=1)
        sub.save()
        self.assertEqual(self.member.refresh_status(), Member.EXPIRED)
        self.assertTrue(self.member.can_check_in())  # inside grace period
        sub.end_date = self.today - timedelta(days=10)
        sub.save()
        self.assertFalse(self.member.can_check_in())

    def test_freeze_extends_expiry(self):
        sub = create_subscription(self.member, self.plan, self.today)
        old_end = sub.end_date
        fr = Freeze.objects.create(member=self.member, start_date=self.today, end_date=self.today + timedelta(days=9))
        fr.apply()
        sub.refresh_from_db()
        self.assertEqual(sub.end_date, old_end + timedelta(days=10))
        self.assertEqual(self.member.refresh_status(), Member.FROZEN)
        self.assertFalse(self.member.can_check_in())
        fr.unfreeze_now()
        sub.refresh_from_db()
        self.assertEqual(sub.end_date, old_end)
        self.assertEqual(self.member.refresh_status(), Member.ACTIVE)


class ViewsTest(Base):
    def setUp(self):
        super().setUp()
        self.owner = User.objects.create_user("owner", password="pass12345", role=User.OWNER, phone="9800000000")
        self.client.force_login(self.owner)

    def test_login_with_phone(self):
        self.client.logout()
        r = self.client.post(reverse("accounts:login"), {"username": "9800000000", "password": "pass12345"})
        self.assertRedirects(r, reverse("reports:dashboard"))

    def test_login_lockout(self):
        self.client.logout()
        for _ in range(6):
            self.client.post(reverse("accounts:login"), {"username": "owner", "password": "wrong"})
        r = self.client.post(reverse("accounts:login"), {"username": "owner", "password": "pass12345"})
        self.assertEqual(r.status_code, 200)  # still locked out

    def test_check_in_blocks_expired(self):
        r = self.client.post(reverse("attendance:check_in"), {"member": self.member.pk})
        self.assertEqual(r.json()["result"], "blocked")
        create_subscription(self.member, self.plan, self.today)
        r = self.client.post(reverse("attendance:check_in"), {"code": str(self.member.qr_token), "method": "qr"})
        self.assertEqual(r.json()["result"], "checkin")
        r = self.client.post(reverse("attendance:check_in"), {"code": self.member.member_id})
        self.assertEqual(r.json()["result"], "checkout")
        self.assertEqual(Attendance.objects.count(), 1)

    def test_receptionist_cannot_open_settings(self):
        rec = User.objects.create_user("rec", password="x", role=User.RECEPTIONIST)
        self.client.force_login(rec)
        self.assertEqual(self.client.get(reverse("gymsettings:settings")).status_code, 403)

    def test_member_portal_only(self):
        u = User.objects.create_user("mem", password="x", role=User.MEMBER)
        self.member.user = u
        self.member.save()
        self.client.force_login(u)
        self.assertRedirects(self.client.get(reverse("members:list")), reverse("members:portal"))
        self.assertEqual(self.client.get(reverse("members:portal")).status_code, 200)

    def test_soft_delete(self):
        self.client.post(reverse("members:delete", args=[self.member.pk]))
        self.assertFalse(Member.objects.filter(pk=self.member.pk).exists())
        self.assertTrue(Member.all_objects.filter(pk=self.member.pk).exists())


class SmokeTest(TestCase):
    """Load demo data and open every main page as the owner."""

    @classmethod
    def setUpTestData(cls):
        call_command("load_demo_data", members=8, stdout=io.StringIO())

    def test_pages_render(self):
        self.client.login(username="admin", password="admin123")
        m = Member.objects.first()
        from payments.models import Payment
        from trainers.models import Staff

        p = Payment.objects.first()
        s = Staff.objects.first()
        urls = [
            "/", "/dashboard/", "/members/", "/members/add/", f"/members/{m.pk}/", f"/members/{m.pk}/edit/",
            f"/members/{m.pk}/id-card.pdf", f"/members/{m.pk}/qr.png", "/members/import/", "/members/?export=xlsx",
            "/members/?export=pdf", "/plans/", "/plans/add/", f"/plans/quote/?plan={Plan.objects.first().pk}",
            "/payments/", "/payments/dues/", "/payments/closing/", f"/payments/{p.pk}/", f"/payments/{p.pk}/invoice.pdf",
            f"/payments/{p.pk}/invoice.pdf?format=thermal", f"/payments/member/{m.pk}/add/", "/attendance/",
            "/attendance/kiosk/", "/staff/", f"/staff/{s.pk}/", "/expenses/", "/expenses/add/",
            "/notifications/", "/notifications/templates/", "/notifications/log/", "/inquiries/",
            "/dashboard/reports/", "/dashboard/reports/expiry/", "/dashboard/reports/attendance/",
            "/dashboard/reports/joins/", "/dashboard/reports/left/", "/dashboard/reports/trainers/",
            "/dashboard/reports/profit/", "/dashboard/reports/profit/?fy=current", "/dashboard/reports/profit/?export=xlsx",
            "/setup/settings/", "/setup/backup/", "/accounts/users/", "/accounts/activity/", "/branches/",
            "/accounts/password-change/", "/sitemap.xml", "/robots.txt",
        ]
        for url in urls:
            with self.subTest(url=url):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 200, f"{url} -> {r.status_code}")

    def test_run_daily(self):
        call_command("run_daily", "--no-backup", stdout=io.StringIO())


class FlowTest(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()  # settings are cached per DB name; start from a fresh, un-configured gym

    def test_setup_wizard_then_add_member_and_renew(self):
        c = self.client
        self.assertRedirects(c.get("/"), reverse("gymsettings:wizard"))
        c.post("/setup/", {"name": "Iron Gym", "tagline": "Lift", "address": "Pokhara", "phone": "061-000000",
                           "email": "", "pan_vat_no": "", "opening_hours": "6-9", "weekly_holiday": "Saturday"})
        c.post("/setup/", {"primary_color": "#ff0000", "secondary_color": "#00ffff", "accent_color": "#ccff00",
                           "date_mode": "BOTH", "default_language": "en", "currency_symbol": "Rs."})
        c.post("/setup/", {"b-name": "Lakeside", "b-code": "pkr", "b-address": "", "b-phone": "",
                           "p-name": "Monthly", "p-category": "Gym", "p-duration_value": 1, "p-duration_unit": "months",
                           "p-price": 2000})
        r = c.post("/setup/", {"username": "boss", "first_name": "Boss", "email": "", "phone": "9811111111",
                               "password1": "Str0ng-pass-99", "password2": "Str0ng-pass-99"})
        self.assertRedirects(r, reverse("reports:dashboard"))
        self.assertTrue(GymSettings.load().setup_complete)
        branch = Branch.objects.get()
        self.assertEqual(branch.code, "PKR")
        plan = Plan.objects.get()

        r = c.post(reverse("members:add"), {
            "full_name": "Hari Gurung", "gender": "M", "phone": "+977-9856000000", "branch": branch.pk,
            "joined_date": timezone.localdate(), "plan": plan.pk, "start_date": timezone.localdate(),
            "discount": 0, "paid_amount": 3000, "payment_method": "esewa", "cf_key": ["Occupation"], "cf_value": ["Teacher"],
        })
        m = Member.objects.get()
        self.assertRedirects(r, reverse("members:detail", args=[m.pk]))
        self.assertEqual(m.member_id, "PKR-0001")
        self.assertEqual(m.phone, "9856000000")
        self.assertEqual(m.custom_fields, {"Occupation": "Teacher"})
        self.assertEqual(m.status, Member.ACTIVE)
        self.assertEqual(m.total_due, Decimal("0"))  # 2000 + 1000 admission, paid 3000

        c.post(reverse("plans:renew", args=[m.pk]), {"plan": plan.pk, "discount": 0, "paid": 1000, "method": "cash"})
        self.assertEqual(m.subscriptions.count(), 2)
        self.assertEqual(m.total_due, Decimal("1000"))

    def test_website_inquiry(self):
        gym = GymSettings.load()
        gym.setup_complete = True
        gym.save()
        r = self.client.post("/", {"name": "Lead", "phone": "9800001111", "message": "hi"})
        self.assertEqual(r.status_code, 302)
        from website.models import Inquiry

        self.assertEqual(Inquiry.objects.count(), 1)
