"""SaaS platform on a single address: gyms live at /g/<slug>/, register themselves, and stay locked until the
platform admin approves them. The platform address itself never shows gym software or gym data."""
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

from django.test import TransactionTestCase, override_settings

from accounts.models import User
from branches.models import Branch
from members.models import Member
from payments.models import Payment


class PathPlatformTest(TransactionTestCase):
    databases = {"default", "registry"}
    HOST = "bishugym.example.test"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.media = Path(tempfile.mkdtemp())
        self.admin = User.objects.create_superuser("platform", "", "pass12345")
        self.override = override_settings(SAAS_MODE=True, SAAS_ROUTING="path", SAAS_PUBLIC_SIGNUP=True,
                                          SAAS_BASE_DOMAIN=self.HOST, ALLOWED_HOSTS=[self.HOST],
                                          TENANTS_DIR=self.tmp, MEDIA_ROOT=self.media)
        self.override.enable()

    def tearDown(self):
        from django.db import connections

        self.override.disable()
        connections["default"].close()
        shutil.rmtree(self.tmp, ignore_errors=True)
        shutil.rmtree(self.media, ignore_errors=True)

    def get(self, url, **kw):
        return self.client.get(url, HTTP_HOST=self.HOST, **kw)

    def post(self, url, data, **kw):
        return self.client.post(url, data, HTTP_HOST=self.HOST, **kw)

    def register(self, slug="gamma", password="Longpass!2083"):
        return self.post("/saas/signup/", {
            "gym_name": slug.title() + " Gym", "slug": slug, "owner_name": "Sita Rai", "owner_phone": "9800000000",
            "owner_username": f"{slug}owner", "password": password, "address": "Pokhara", "note": "Two branches"})

    def approve(self, slug="gamma"):
        from tenants.models import Tenant

        t = Tenant.objects.using("registry").get(slug=slug)
        self.client.force_login(self.admin)
        r = self.post("/saas/", {"tenant": t.pk, "action": "approve", "monthly_fee": "2000", "trial_days": "30"})
        self.client.logout()
        t.refresh_from_db(using="registry")
        return t

    def test_platform_shows_no_gym_software(self):
        self.assertRedirects(self.get("/"), "/saas/signup/", fetch_redirect_response=False)
        self.client.force_login(self.admin)
        for url in ["/dashboard/", "/members/", "/payments/", "/setup/", "/setup/settings/"]:
            with self.subTest(url=url):
                self.assertRedirects(self.get(url), "/saas/", fetch_redirect_response=False)
        r = self.get("/saas/")
        self.assertContains(r, "Platform dashboard")
        self.assertNotContains(r, "Search member")  # gym top bar hidden on the platform

    def test_register_pending_until_approved_then_owner_logs_in(self):
        from tenants.models import Tenant

        r = self.register()
        self.assertContains(r, "will be checked and approved")
        self.assertContains(r, f"http://{self.HOST}/g/gamma/accounts/login/")
        t = Tenant.objects.using("registry").get(slug="gamma")
        self.assertTrue(t.is_pending)
        self.assertNotEqual(t.pending_password, "Longpass!2083")  # stored hashed
        self.assertFalse(t.db_path.exists())

        # nothing works for a pending gym: no login, no website
        self.assertContains(self.get("/g/gamma/accounts/login/"), "Waiting for approval", status_code=403)
        self.assertContains(self.get("/g/gamma/"), "Waiting for approval", status_code=403)

        # the admin sees the request and its details
        self.client.force_login(self.admin)
        r = self.get("/saas/")
        self.assertContains(r, "waiting for your approval")
        self.assertContains(r, "Pokhara")
        self.client.logout()

        t = self.approve()
        self.assertFalse(t.is_pending)
        self.assertEqual(t.pending_password, "")
        self.assertEqual((t.monthly_fee, t.trial_days), (Decimal("2000"), 30))
        self.assertTrue(t.db_path.exists())

        # the owner logs in with the password chosen at registration
        r = self.post("/g/gamma/accounts/login/", {"username": "gammaowner", "password": "Longpass!2083"})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r["Location"].startswith("/g/gamma/"), r["Location"])
        r = self.get("/g/gamma/members/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'href="/g/gamma/members/')  # every link stays inside the gym
        self.assertNotContains(r, 'href="/members/')
        self.assertContains(r, "/static/")
        self.assertNotContains(r, "/g/gamma/static/")
        # a gym owner can't reach the platform console from inside a gym
        self.assertEqual(self.get("/g/gamma/saas/").status_code, 404)

    def test_no_gym_page_links_outside_its_gym(self):
        import re

        self.register()
        self.approve()
        self.post("/g/gamma/accounts/login/", {"username": "gammaowner", "password": "Longpass!2083"})
        pages = ["", "dashboard/", "attendance/kiosk/", "attendance/", "members/", "members/add/", "plans/",
                 "plans/holidays/", "payments/", "payments/dues/", "payments/closing/", "expenses/", "workouts/",
                 "classes/", "challenges/", "staff/", "inventory/shop/", "setup/settings/", "setup/devices/",
                 "website/design/", "website/gallery/", "inquiries/", "dashboard/reports/", "accounts/users/",
                 "manifest.webmanifest", "sw.js"]
        allowed = ("/g/gamma/", "/static/", "/media/", "//")
        for page in pages:
            with self.subTest(page=page):
                r = self.get("/g/gamma/" + page)
                self.assertEqual(r.status_code, 200, page)
                body = r.content.decode()
                bad = [u for u in re.findall(r'(?:href|action|src)="(/[^"]*)"', body) if not u.startswith(allowed)]
                bad += [u for u in re.findall(r'"(?:start_url|scope|url|src)": "(/[^"]*)"', body)
                        if not u.startswith(allowed)]
                self.assertEqual(bad, [], page)

    def test_reject_removes_request(self):
        from tenants.models import Tenant

        self.register("delta")
        t = Tenant.objects.using("registry").get(slug="delta")
        self.client.force_login(self.admin)
        self.post("/saas/", {"tenant": t.pk, "action": "reject"})
        self.assertFalse(Tenant.objects.using("registry").filter(slug="delta").exists())
        self.assertEqual(self.get("/g/delta/").status_code, 404)
        self.client.logout()
        self.assertContains(self.register("delta"), "will be checked")  # address is free again

    def test_gym_login_does_not_log_out_platform_admin(self):
        self.register()
        self.approve()
        self.client.force_login(self.admin)
        self.post("/g/gamma/accounts/login/", {"username": "gammaowner", "password": "Longpass!2083"})
        self.assertEqual(self.get("/g/gamma/members/").status_code, 200)
        self.assertEqual(self.get("/saas/").status_code, 200)  # still the platform admin here
        self.assertEqual(self.get("/g/gamma/members/").status_code, 200)  # and still the owner there

    def test_logged_in_non_admin_gets_refusal_not_redirect_loop(self):
        staff = User.objects.create_user("clerk", "", "pass12345")
        self.client.force_login(staff)
        self.assertContains(self.get("/saas/"), "Platform admin only", status_code=403)

    def test_dashboard_totals_come_from_each_gym(self):
        from tenants.db import use_tenant

        self.register()
        t = self.approve()
        with use_tenant(t):
            m = Member.objects.create(full_name="Hari", gender="M", phone="9841000001", branch=Branch.objects.first(),
                                      status=Member.ACTIVE)
            Payment.objects.create(member=m, branch=m.branch, amount=Decimal("2500"))
            Payment.objects.create(member=m, branch=m.branch, amount=Decimal("500"), kind="refund")
            Payment.objects.create(member=m, branch=m.branch, amount=Decimal("9999"), is_deleted=True)
        self.assertFalse(Member.objects.exists())  # the platform database holds no gym data
        self.client.force_login(self.admin)
        r = self.get("/saas/")
        stats = r.context["gyms"][0].stats
        self.assertEqual((stats["active_members"], stats["income_month"]), (1, Decimal("2000")))
        self.assertEqual(r.context["counts"]["total"], 1)
        self.assertEqual(r.context["mrr"], Decimal("2000"))
