"""Tests for workouts, classes, inventory, challenges, API, PWA, BS picker, biometric sync and SaaS tenants."""
import io
import shutil
import tempfile
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from django.core.management import call_command
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from attendance.models import Attendance, BiometricDevice
from branches.models import Branch
from gymsettings.models import GymSettings
from members.models import BodyMeasurement, Member
from payments.models import Charge
from payments.services import record_payment
from plans.models import Plan
from plans.services import create_subscription


class Base(TestCase):
    def setUp(self):
        gym = GymSettings.load()
        gym.setup_complete = True
        gym.save()
        self.today = timezone.localdate()
        self.branch = Branch.objects.create(name="Main", code="KTM")
        self.plan = Plan.objects.create(name="Monthly", price=2500)
        self.owner = User.objects.create_user("owner", password="pass12345", role=User.OWNER)
        self.client.force_login(self.owner)

    def member(self, name="Ram Thapa", phone="9841000000", active=True, **kw):
        m = Member.objects.create(full_name=name, gender=kw.pop("gender", "M"), phone=phone, branch=self.branch, **kw)
        if active:
            create_subscription(m, self.plan, self.today)
        m.refresh_status()
        return m


class ClassBookingTest(Base):
    def test_capacity_waitlist_and_promotion(self):
        from classes.models import BookingError, GymClass, book, cancel

        d = self.today + timedelta(days=1)
        c = GymClass.objects.create(name="Yoga", branch=self.branch, days=str(d.weekday()), start_time=time(6, 0),
                                    end_time=time(7, 0), capacity=2)
        a, b, x = self.member("A", "9841000001"), self.member("B", "9841000002"), self.member("C", "9841000003")
        self.assertEqual(book(c, a, d).status, "booked")
        self.assertEqual(book(c, b, d).status, "booked")
        wait = book(c, x, d)
        self.assertEqual(wait.status, "waitlist")
        self.assertEqual(wait.waitlist_position, 1)
        with self.assertRaises(BookingError):
            book(c, a, d)  # duplicate
        promoted = cancel(a.class_bookings.get())
        self.assertEqual(promoted.member, x)
        self.assertEqual(c.booked_count(d), 2)

    def test_inactive_member_cannot_book(self):
        from classes.models import BookingError, GymClass, book

        d = self.today + timedelta(days=1)
        c = GymClass.objects.create(name="Zumba", branch=self.branch, days=str(d.weekday()), start_time=time(6, 0),
                                    end_time=time(7, 0))
        with self.assertRaises(BookingError):
            book(c, self.member(active=False), d)

    def test_pages(self):
        from classes.models import GymClass

        c = GymClass.objects.create(name="HIIT", branch=self.branch, days="0,1,2,3,4,5,6", start_time=time(6, 0),
                                    end_time=time(7, 0))
        self.assertContains(self.client.get(reverse("classes:timetable")), "HIIT")
        self.assertEqual(self.client.get(reverse("classes:roster", args=[c.pk, self.today.isoformat()])).status_code, 200)
        r = self.client.post(reverse("classes:add"), {"name": "Spin", "category": "Spinning", "branch": self.branch.pk,
                                                      "weekdays": ["1", "3"], "start_time": "17:00", "end_time": "18:00",
                                                      "capacity": 10, "color": "#00e5ff", "members_only": "on",
                                                      "is_active": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(GymClass.objects.get(name="Spin").days, "1,3")


class ShopLockerTest(Base):
    def test_sale_on_bill_and_payment_allocation(self):
        from inventory.models import Product

        m = self.member()
        record_payment(m, m.total_due, notify=False)  # clear plan fees
        p = Product.objects.create(name="Shake", price=150, cost_price=70, stock=3, low_stock_level=1)
        self.client.post(reverse("inventory:sell"), {"product": p.pk, "quantity": 2, "member": m.pk, "pay": "bill"})
        p.refresh_from_db()
        self.assertEqual(p.stock, 1)
        self.assertEqual(m.total_due, Decimal("300"))
        pay = record_payment(m, 300, notify=False)  # auto-allocates to the charge
        self.assertEqual(pay.charge.kind, "product")
        self.assertEqual(m.total_due, Decimal("0"))
        # out of stock protection
        self.client.post(reverse("inventory:sell"), {"product": p.pk, "quantity": 5})
        p.refresh_from_db()
        self.assertEqual(p.stock, 1)

    def test_walkin_sale_counts_in_profit(self):
        from inventory.models import Product, Sale

        p = Product.objects.create(name="Water", price=40, stock=10)
        self.client.post(reverse("inventory:sell"), {"product": p.pk, "quantity": 5})
        self.assertEqual(Sale.objects.get().total, Decimal("200"))
        r = self.client.get(reverse("reports:report", args=["profit"]))
        self.assertContains(r, "200")

    def test_locker_assignment_creates_charge(self):
        from inventory.models import Locker

        m = self.member()
        lk = Locker.objects.create(branch=self.branch, number="7", monthly_fee=300)
        self.client.post(reverse("inventory:locker_assign", args=[lk.pk]), {"member": m.pk, "months": 2})
        self.assertEqual(Charge.objects.get(member=m).amount, Decimal("600"))
        self.assertEqual(lk.current.member, m)
        self.client.post(reverse("inventory:locker_assign", args=[lk.pk]), {"member": m.pk, "months": 1})
        self.assertEqual(Charge.objects.count(), 1)  # already taken

    def test_equipment_maintenance_due(self):
        from inventory.models import Equipment

        e = Equipment.objects.create(branch=self.branch, name="Treadmill", maintenance_interval_days=30,
                                     last_maintenance=self.today - timedelta(days=40))
        self.assertTrue(e.maintenance_due)
        self.client.post(reverse("inventory:maintenance", args=[e.pk]), {"work_done": "Belt", "cost": 500})
        e.refresh_from_db()
        self.assertFalse(e.maintenance_due)
        from expenses.models import Expense

        self.assertEqual(Expense.objects.get().amount, Decimal("500"))


class WorkoutTest(Base):
    def test_smart_suggestion(self):
        from workouts.suggest import suggest_for_member

        m = self.member(goal="Weight loss", dob=self.today - timedelta(days=30 * 365))
        BodyMeasurement.objects.create(member=m, weight=92, height=172)
        plan, diet, p = suggest_for_member(m, self.owner)
        self.assertEqual(p["goal"], "weight_loss")
        self.assertGreater(p["bmi"], 30)
        self.assertGreaterEqual(plan.days.count(), 3)
        self.assertTrue(plan.days.first().items.exists())
        self.assertTrue(diet.items.exists())
        self.assertLess(diet.target_calories, p["bmr"] * 1.55)  # deficit
        mw = m.workouts.get(is_active=True)
        days = list(plan.days.all())
        self.assertEqual(mw.day_for(mw.start_date + timedelta(days=1)), days[1])

    def test_builder_and_portal(self):
        from workouts.library import ensure_library
        from workouts.models import Exercise, WorkoutPlan

        ensure_library()
        r = self.client.post(reverse("workouts:plan_add"), {"name": "PPL", "goal": "muscle_gain", "level": "intermediate",
                                                            "is_template": "on"})
        plan = WorkoutPlan.objects.get(name="PPL")
        self.assertRedirects(r, reverse("workouts:plan", args=[plan.pk]))
        self.client.post(reverse("workouts:plan", args=[plan.pk]), {"action": "add_day", "title": "Push"})
        day = plan.days.get()
        self.client.post(reverse("workouts:plan", args=[plan.pk]), {
            "action": "add_item", "day": day.pk, "exercise": Exercise.objects.first().pk, "sets": 4, "reps": "8",
            "rest_seconds": 90, "notes": ""})
        self.assertEqual(day.items.count(), 1)
        m = self.member()
        self.client.post(reverse("workouts:assign", args=[m.pk]), {"plan": plan.pk})
        u = User.objects.create_user("mem", password="x", role=User.MEMBER)
        m.user = u
        m.save()
        self.client.force_login(u)
        r = self.client.get(reverse("members:portal_training"))
        self.assertContains(r, "PPL")
        self.assertContains(self.client.get(reverse("members:portal")), "Workout of the day")


class ChallengeTest(Base):
    def test_leaderboard_and_badges(self):
        from challenges.models import Challenge, longest_streak, member_badges

        a, b = self.member("A", "9841000001"), self.member("B", "9841000002")
        for i in range(8):
            Attendance.objects.create(member=a, branch=self.branch, date=self.today - timedelta(days=i))
        Attendance.objects.create(member=b, branch=self.branch, date=self.today)
        ch = Challenge.objects.create(title="Most visits", metric="checkins", open_to_all=True,
                                      start_date=self.today - timedelta(days=30), end_date=self.today, target=5)
        rows = ch.leaderboard()
        self.assertEqual(rows[0]["member"], a)
        self.assertTrue(rows[0]["done"])
        self.assertEqual(longest_streak([self.today - timedelta(days=i) for i in (0, 1, 2, 5)]), 3)
        keys = {x["key"] for x in member_badges(a)}
        self.assertTrue({"first", "streak7"} <= keys)
        self.assertEqual(self.client.get(reverse("challenges:board")).status_code, 200)


class ApiTest(Base):
    def test_token_members_checkin_and_me(self):
        m = self.member()
        r = self.client.post("/api/v1/auth/token/", {"username": "owner", "password": "pass12345"})
        token = r.json()["token"]
        self.client.logout()
        auth = {"HTTP_AUTHORIZATION": f"Token {token}"}
        r = self.client.get("/api/v1/members/?search=Ram", **auth)
        self.assertEqual(r.json()["count"], 1)
        r = self.client.post("/api/v1/check-in/", {"code": m.member_id}, **auth)
        self.assertEqual(r.json()["result"], "checkin")
        r = self.client.post("/api/v1/payments/", {"member": m.pk, "amount": "500", "method": "esewa"}, **auth)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.client.get("/api/v1/plans/", **auth).status_code, 200)

        u = User.objects.create_user("mem", password="pw123456", role=User.MEMBER)
        m.user = u
        m.save()
        tok = self.client.post("/api/v1/auth/token/", {"username": "mem", "password": "pw123456"}).json()["token"]
        mauth = {"HTTP_AUTHORIZATION": f"Token {tok}"}
        self.assertEqual(self.client.get("/api/v1/me/", **mauth).json()["member_id"], m.member_id)
        self.assertEqual(self.client.get("/api/v1/members/", **mauth).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/members/").status_code, 401)


class PwaBsTest(Base):
    def test_manifest_sw_icon_offline(self):
        self.client.logout()
        self.assertEqual(self.client.get("/manifest.webmanifest").json()["display"], "standalone")
        self.assertContains(self.client.get("/sw.js"), "caches.open")
        r = self.client.get("/pwa-icon-192.png")
        self.assertEqual(r["Content-Type"], "image/png")
        self.assertEqual(self.client.get("/offline/").status_code, 200)

    def test_bs_calendar(self):
        from gymsettings.nepal import to_bs

        bs = to_bs(self.today)
        d = self.client.get(f"/setup/bs-calendar/?ad={self.today.isoformat()}").json()
        self.assertEqual((d["year"], d["month"], d["day"]), (bs.year, bs.month, bs.day))
        g = self.client.get(f"/setup/bs-calendar/?year={bs.year}&month={bs.month}").json()
        self.assertIn(self.today.isoformat(), g["days"])
        self.assertTrue(29 <= len(g["days"]) <= 32)
        self.assertEqual(self.client.get("/setup/bs-calendar/?year=x").status_code, 400)

    def test_whatsapp_link(self):
        from gymsettings.templatetags.gym_tags import wa_link

        self.assertTrue(wa_link("+977-9841000000", "hi there").startswith("https://wa.me/9779841000000?text=hi%20there"))


class FakeZK:
    """Stands in for pyzk's ZK class."""
    records = []

    def __init__(self, *a, **kw):
        pass

    def connect(self):
        return self

    def disable_device(self):
        pass

    def enable_device(self):
        pass

    def disconnect(self):
        pass

    def get_attendance(self):
        return self.records


class BiometricTest(Base):
    def test_sync_creates_checkin_and_checkout(self):
        from attendance.biometric import sync_device

        m = self.member(biometric_id=15)
        dev = BiometricDevice.objects.create(branch=self.branch, ip="192.168.1.50",
                                             last_sync=timezone.now() - timedelta(days=2))
        y = self.today - timedelta(days=1)
        t0 = datetime(y.year, y.month, y.day, 6, 0)  # yesterday 06:00 local (never crosses midnight)
        t0 = timezone.make_aware(t0)
        FakeZK.records = [SimpleNamespace(user_id="15", timestamp=t0.replace(tzinfo=None)),
                          SimpleNamespace(user_id="15", timestamp=(t0 + timedelta(minutes=75)).replace(tzinfo=None)),
                          SimpleNamespace(user_id="99", timestamp=(t0 + timedelta(minutes=5)).replace(tzinfo=None))]
        ins, outs, unknown = sync_device(dev, FakeZK)
        self.assertEqual((ins, outs, unknown), (1, 1, ["99"]))
        a = Attendance.objects.get(member=m)
        self.assertEqual(a.method, "bio")
        self.assertIsNotNone(a.check_out)
        self.assertEqual(sync_device(dev, FakeZK)[:2], (0, 0))  # already synced


class TenantTest(TransactionTestCase):
    """SaaS: every gym gets its own database file; requests are routed by subdomain."""

    databases = {"default", "registry"}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        from django.db import connections

        connections["default"].close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_provision_route_isolate_and_suspend(self):
        with override_settings(SAAS_MODE=True, SAAS_BASE_DOMAIN="gymapp.test", TENANTS_DIR=self.tmp,
                               SAAS_PUBLIC_SIGNUP=True):
            from tenants.db import use_tenant
            from tenants.models import Tenant, TenantInvoice
            from tenants.services import provision

            a = provision("alpha", "Alpha Gym", "alphaowner", "pass12345!")
            b = provision("beta", "Beta Gym", "betaowner", "pass12345!")
            self.assertTrue(a.db_path.exists() and b.db_path.exists())
            with use_tenant(a):
                Member.objects.create(full_name="Only In Alpha", gender="M", phone="9841000000",
                                      branch=Branch.objects.first())
            with use_tenant(b):
                self.assertFalse(Member.objects.filter(full_name="Only In Alpha").exists())
                self.assertEqual(GymSettings.load().name, "Beta Gym")
            self.assertFalse(Member.objects.exists())  # main DB untouched

            r = self.client.post("/accounts/login/", {"username": "alphaowner", "password": "pass12345!"},
                                 HTTP_HOST="alpha.gymapp.test")
            self.assertEqual(r.status_code, 302)
            r = self.client.get("/members/", HTTP_HOST="alpha.gymapp.test")
            self.assertContains(r, "Only In Alpha")
            self.assertEqual(self.client.get("/", HTTP_HOST="nope.gymapp.test").status_code, 404)

            Tenant.objects.using("registry").filter(pk=a.pk).update(paid_until=timezone.localdate() - timedelta(days=1))
            self.assertEqual(self.client.get("/members/", HTTP_HOST="alpha.gymapp.test").status_code, 402)
            a.refresh_from_db(using="registry")
            TenantInvoice.record(a, 2)
            self.assertEqual(self.client.get("/members/", HTTP_HOST="alpha.gymapp.test").status_code, 200)

            # signup page on the main domain only files a request; the gym is not usable until approved
            r = self.client.post("/saas/signup/", {"gym_name": "Gamma", "slug": "gamma", "owner_name": "G",
                                                   "owner_username": "g", "owner_phone": "9800000000",
                                                   "password": "Longpass!2083"},
                                 HTTP_HOST="gymapp.test")
            self.assertContains(r, "will be checked and approved")
            gamma = Tenant.objects.using("registry").get(slug="gamma")
            self.assertTrue(gamma.is_pending)
            self.assertFalse(gamma.db_path.exists())
            self.assertEqual(self.client.get("/accounts/login/", HTTP_HOST="gamma.gymapp.test").status_code, 403)


class SmokeNewPages(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("load_demo_data", members=6, stdout=io.StringIO())

    def test_pages(self):
        from challenges.models import Challenge
        from classes.models import GymClass
        from workouts.models import DietPlan, WorkoutPlan

        self.client.login(username="admin", password="admin123")
        m = Member.objects.filter(status=Member.ACTIVE).first()
        c = GymClass.objects.first()
        urls = ["/workouts/", "/workouts/?tab=exercises", "/workouts/?tab=diets", "/workouts/?tab=foods",
                f"/workouts/plan/{WorkoutPlan.objects.first().pk}/", f"/workouts/diet/{DietPlan.objects.first().pk}/",
                f"/workouts/member/{m.pk}/preview/", "/classes/", f"/classes/{c.pk}/{timezone.localdate()}/",
                "/inventory/equipment/", "/inventory/shop/", "/inventory/lockers/", "/challenges/",
                f"/challenges/{Challenge.objects.first().pk}/", "/setup/devices/", "/api/v1/", "/members/?partial=1&q=a",
                f"/members/{m.pk}/", "/", "/payments/dues/", "/payments/closing/", "/dashboard/reports/profit/"]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200, url)
        self.client.logout()
        self.client.login(username="member", password="member123")
        for url in ["/members/portal/", "/members/portal/training/", "/classes/my/", "/challenges/my/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200, url)
