"""Multi-vendor: super admin adds gyms with generated logins, forced password change, per-gym media,
website layouts / design, and the photo gallery."""
import io
import shutil
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase, override_settings

from accounts.models import User
from gymsettings.models import GymSettings

from .models import GalleryAlbum, GalleryImage

MEDIA = tempfile.mkdtemp()


def jpeg(name="p.jpg", size=(3000, 2000)):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(buf, "JPEG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


@override_settings(MEDIA_ROOT=MEDIA)
class WebsiteDesignGalleryTest(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()  # GymSettings is cached; the DB rollback between tests does not reset the cache
        gym = GymSettings.load()
        gym.setup_complete = True
        gym.save()
        self.owner = User.objects.create_user("owner", password="pass12345", role=User.OWNER)
        self.client.force_login(self.owner)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def test_every_layout_renders_and_preview(self):
        for layout, _ in GymSettings.LAYOUTS:
            gym = GymSettings.load()
            gym.site_layout = layout
            gym.save()
            r = self.client.get("/")
            self.assertContains(r, f"site-{layout}")
        r = self.client.get("/?layout=minimal")  # staff preview of an unsaved layout
        self.assertContains(r, "site-minimal")
        self.assertContains(r, "Previewing")
        self.client.logout()
        r = self.client.get("/?layout=minimal")  # visitors cannot switch
        self.assertNotContains(r, "site-minimal")

    def test_design_save_palette_font_sections(self):
        from plans.models import Plan

        Plan.objects.create(name="Monthly", price=2500)
        r = self.client.post("/website/design/", {
            "site_layout": "split", "site_palette": "ocean", "primary_color": "#000000", "secondary_color": "#000000",
            "accent_color": "#000000", "site_font": "playfair", "site_mode": "light", "hero_headline": "Lift Nepal",
            "tagline": "Strong", "about": "", "site_sections": "join,plans,bogus,plans"})
        self.assertEqual(r.status_code, 302)
        gym = GymSettings.load()
        self.assertEqual((gym.site_layout, gym.primary_color, gym.site_mode), ("split", "#0077ff", "light"))
        self.assertEqual(gym.site_sections, "join,plans")
        r = self.client.get("/")
        self.assertContains(r, "Lift Nepal")
        self.assertContains(r, "Playfair")
        self.assertContains(r, 'data-theme="light"')
        self.assertNotContains(r, 'id="bmi"')
        html = r.content.decode()
        self.assertLess(html.index('id="join"'), html.index('id="plans"'))  # owner's order

    def test_settings_page_still_saves(self):
        """The old settings form must not choke on the new design fields."""
        form_page = self.client.get("/setup/settings/")
        form = form_page.context["form"]
        data = {k: v for k, v in form.initial.items() if v not in (None, "") and not hasattr(v, "url")}
        for k, v in list(data.items()):
            if v is False:
                data.pop(k)
        data["name"] = "Renamed Gym"
        r = self.client.post("/setup/settings/", data)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        self.assertEqual(GymSettings.load().name, "Renamed Gym")
        self.assertEqual(GymSettings.load().site_layout, "classic")

    def test_album_upload_share_and_privacy(self):
        r = self.client.post("/website/gallery/", {"title": "Dashain Party", "is_public": "on"})
        a = GalleryAlbum.objects.get()
        self.assertRedirects(r, f"/website/gallery/{a.pk}/")
        self.assertEqual(a.slug, "dashain-party")
        r = self.client.post(f"/website/gallery/{a.pk}/", {"action": "upload", "photos": [jpeg("a.jpg"), jpeg("b.png")]})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(a.images.count(), 2)
        img = a.images.first()
        from PIL import Image

        with Image.open(img.image.path) as im:
            self.assertLessEqual(max(im.size), 1920)  # big phone photo was resized
        a.refresh_from_db()
        self.assertIsNotNone(a.cover)

        r = self.client.get("/gallery/dashain-party/")
        self.assertContains(r, "Dashain Party")
        self.assertContains(r, "og:image")
        self.assertContains(r, "wa.me")
        self.assertContains(self.client.get("/gallery/"), "Dashain Party")
        self.assertContains(self.client.get("/"), img.image.url)  # home page gallery

        a.is_public = False
        a.save()
        self.assertEqual(self.client.get("/gallery/dashain-party/").status_code, 200)  # staff still see it
        self.client.logout()
        self.assertEqual(self.client.get("/gallery/dashain-party/").status_code, 404)
        self.assertNotContains(self.client.get("/gallery/"), "Dashain Party")
        self.assertNotContains(self.client.get("/"), img.image.url)

    def test_bad_upload_and_photo_actions(self):
        a = GalleryAlbum.objects.create(title="Meet")
        bad = SimpleUploadedFile("x.exe", b"MZ...", content_type="application/octet-stream")
        r = self.client.post(f"/website/gallery/{a.pk}/", {"action": "upload", "photos": [bad]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(a.images.count(), 0)
        self.client.post(f"/website/gallery/{a.pk}/", {"action": "upload", "photos": [jpeg(), jpeg()]})
        first, second = a.images.all()
        self.client.post(f"/website/photo/{second.pk}/", {"action": "cover"})
        self.client.post(f"/website/photo/{first.pk}/", {"action": "caption", "caption": "Winners"})
        a.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual((a.cover_id, first.caption), (second.pk, "Winners"))
        self.client.post(f"/website/photo/{first.pk}/", {"action": "delete"})
        self.assertEqual(a.images.count(), 1)
        self.client.post(f"/website/gallery/{a.pk}/delete/")
        self.assertFalse(GalleryAlbum.objects.exists() or GalleryImage.objects.exists())

    def test_receptionist_cannot_design(self):
        rec = User.objects.create_user("rec", password="pass12345", role=User.RECEPTIONIST)
        self.client.force_login(rec)
        self.assertEqual(self.client.get("/website/design/").status_code, 403)
        self.assertEqual(self.client.get("/website/gallery/").status_code, 403)


class MultiVendorTest(TransactionTestCase):
    """Super admin adds gyms; owners get generated logins and must change them."""

    databases = {"default", "registry"}
    HOST = "gymapp.test"

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.tmp = Path(tempfile.mkdtemp())
        self.media = Path(tempfile.mkdtemp())
        gym = GymSettings.load()
        gym.setup_complete = True
        gym.save()
        self.admin = User.objects.create_superuser("platform", "", "pass12345")

    def tearDown(self):
        from django.db import connections

        connections["default"].close()
        shutil.rmtree(self.tmp, ignore_errors=True)
        shutil.rmtree(self.media, ignore_errors=True)

    def test_add_gym_force_change_reset_and_media(self):
        with override_settings(SAAS_MODE=True, SAAS_BASE_DOMAIN=self.HOST, TENANTS_DIR=self.tmp, MEDIA_ROOT=self.media):
            from tenants.db import use_tenant
            from tenants.models import Tenant

            # public signup is off; only the super admin adds gyms
            self.assertEqual(self.client.get("/saas/signup/", HTTP_HOST=self.HOST).status_code, 404)
            self.client.force_login(self.admin)
            r = self.client.post("/saas/add/", {
                "gym_name": "Power House", "slug": "powerhouse", "owner_name": "Ram Thapa", "owner_phone": "9841000000",
                "owner_email": "", "owner_username": "", "monthly_fee": "2000", "trial_days": "30", "domain": ""},
                HTTP_HOST=self.HOST)
            self.assertContains(r, "powerhouse_admin")
            password = r.context["password"]
            self.assertGreaterEqual(len(password), 10)
            t = Tenant.objects.using("registry").get(slug="powerhouse")
            self.assertEqual((t.owner_username, t.owner_name), ("powerhouse_admin", "Ram Thapa"))
            self.client.logout()

            host = "powerhouse." + self.HOST
            r = self.client.post("/accounts/login/", {"username": "powerhouse_admin", "password": password}, HTTP_HOST=host)
            self.assertEqual(r.status_code, 302)
            r = self.client.get("/members/", HTTP_HOST=host)  # blocked until the password is changed
            self.assertRedirects(r, "/accounts/password-change/", fetch_redirect_response=False)
            r = self.client.post("/accounts/password-change/", {
                "old_password": password, "new_password1": "MyOwnPass!2083", "new_password2": "MyOwnPass!2083"},
                HTTP_HOST=host)
            self.assertRedirects(r, "/website/design/", fetch_redirect_response=False)
            self.assertEqual(self.client.get("/members/", HTTP_HOST=host).status_code, 200)

            # the owner's uploads land in the gym's own media folder
            r = self.client.post("/website/gallery/", {"title": "Opening", "is_public": "on"}, HTTP_HOST=host)
            with use_tenant(t):
                a = GalleryAlbum.objects.get()
            self.client.post(f"/website/gallery/{a.pk}/", {"action": "upload", "photos": [jpeg()]}, HTTP_HOST=host)
            with use_tenant(t):
                name = GalleryImage.objects.get().image.name
            self.assertTrue(name.startswith("t/powerhouse/gallery/"), name)
            self.assertTrue((self.media / name).exists())
            self.assertFalse(GalleryImage.objects.exists())  # main database untouched

            # super admin resets a forgotten password
            self.client.logout()
            self.client.force_login(self.admin)
            r = self.client.post("/saas/", {"tenant": t.pk, "action": "reset"}, HTTP_HOST=self.HOST)
            new_password = r.context["password"]
            self.assertNotEqual(new_password, password)
            self.client.logout()
            self.assertEqual(self.client.post("/accounts/login/", {"username": "powerhouse_admin",
                                                                    "password": "MyOwnPass!2083"}, HTTP_HOST=host).status_code, 200)
            r = self.client.post("/accounts/login/", {"username": "powerhouse_admin", "password": new_password},
                                 HTTP_HOST=host)
            self.assertEqual(r.status_code, 302)
            self.assertRedirects(self.client.get("/", HTTP_HOST=host), "/accounts/password-change/",
                                 fetch_redirect_response=False)

    def test_tenant_owner_cannot_use_platform_admin(self):
        with override_settings(SAAS_MODE=True, SAAS_BASE_DOMAIN=self.HOST, TENANTS_DIR=self.tmp, MEDIA_ROOT=self.media):
            from tenants.services import provision

            provision("alpha", "Alpha", "alphaowner", "pass12345!")
            host = "alpha." + self.HOST
            self.client.post("/accounts/login/", {"username": "alphaowner", "password": "pass12345!"}, HTTP_HOST=host)
            self.assertEqual(self.client.get("/saas/add/", HTTP_HOST=host).status_code, 404)

    def test_duplicate_slug_rejected(self):
        with override_settings(SAAS_MODE=True, SAAS_BASE_DOMAIN=self.HOST, TENANTS_DIR=self.tmp, MEDIA_ROOT=self.media):
            self.client.force_login(self.admin)
            data = {"gym_name": "A", "slug": "same", "owner_name": "A", "owner_phone": "9841000000",
                    "monthly_fee": "1500", "trial_days": "14"}
            self.client.post("/saas/add/", data, HTTP_HOST=self.HOST)
            r = self.client.post("/saas/add/", data, HTTP_HOST=self.HOST)
            self.assertContains(r, "That address is taken")
