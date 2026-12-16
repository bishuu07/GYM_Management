"""Gym holidays (closed days given back), hold/freeze interplay, access cards and door-device access push."""
from datetime import timedelta
from types import SimpleNamespace

from django.urls import reverse

from accounts.models import User
from attendance.models import Attendance, BiometricDevice
from members.models import Freeze, Member, normalize_card
from plans.models import Holiday
from plans.services import apply_holiday, create_subscription, remove_holiday, renewal_start_date

from .tests import Base


def holiday(start, days, name="Dashain"):
    h = Holiday.objects.create(name=name, start_date=start, end_date=start + timedelta(days=days - 1))
    apply_holiday(h)
    return h


class HolidayTest(Base):
    def test_holiday_extends_and_undo(self):
        sub = create_subscription(self.member, self.plan, self.today)
        end = sub.end_date
        h = holiday(self.today + timedelta(days=5), 5)
        sub.refresh_from_db()
        self.assertEqual(sub.end_date, end + timedelta(days=5))
        self.assertEqual(apply_holiday(h), 0)  # second call gives nothing twice
        remove_holiday(h)
        sub.refresh_from_db()
        self.assertEqual(sub.end_date, end)

    def test_plan_ending_inside_holiday_skips_the_closed_days(self):
        sub = create_subscription(self.member, self.plan, self.today - timedelta(days=20))
        sub.end_date = self.today + timedelta(days=2)
        sub.save()
        holiday(self.today, 5)  # today..today+4; plan covers 3 of those days
        sub.refresh_from_db()
        self.assertEqual(sub.end_date, self.today + timedelta(days=4 + 3))

    def test_plan_bought_after_holiday_was_declared(self):
        holiday(self.today + timedelta(days=10), 5)
        sub = create_subscription(self.member, self.plan, self.today)
        self.assertEqual(sub.end_date, self.plan.end_date_for(self.today) + timedelta(days=5))
        self.assertEqual(self.member.holiday_credits.get().days, 5)

    def test_queued_renewal_moves_not_the_old_plan(self):
        first = create_subscription(self.member, self.plan, self.today)
        second = create_subscription(self.member, self.plan, renewal_start_date(self.member))
        first_end, second_end = first.end_date, second.end_date
        holiday(self.today + timedelta(days=3), 4)
        first.refresh_from_db(), second.refresh_from_db()
        self.assertEqual(first.end_date, first_end)
        self.assertEqual(second.end_date, second_end + timedelta(days=4))

    def test_member_without_plan_on_those_days_gets_nothing(self):
        create_subscription(self.member, self.plan, self.today)
        h = holiday(self.today + timedelta(days=200), 3)
        self.assertEqual(h.credits.count(), 0)

    def test_hold_and_holiday_are_not_counted_twice(self):
        sub = create_subscription(self.member, self.plan, self.today)
        end = sub.end_date
        holiday(self.today + timedelta(days=2), 3)  # +3
        fr = Freeze.objects.create(member=self.member, start_date=self.today, end_date=self.today + timedelta(days=9))
        fr.apply()  # 10 held days, 3 of them already holiday -> +7
        sub.refresh_from_db()
        self.assertEqual(sub.end_date, end + timedelta(days=10))
        fr.unfreeze_now()  # nothing used yet -> the 7 hold days come off, the holiday stays
        sub.refresh_from_db()
        self.assertEqual(sub.end_date, end + timedelta(days=3))

    def test_holiday_after_hold_skips_frozen_days(self):
        sub = create_subscription(self.member, self.plan, self.today)
        end = sub.end_date
        fr = Freeze.objects.create(member=self.member, start_date=self.today, end_date=self.today + timedelta(days=4))
        fr.apply()  # +5
        holiday(self.today + timedelta(days=3), 4)  # days 3,4 frozen; 5,6 count -> +2
        sub.refresh_from_db()
        self.assertEqual(sub.end_date, end + timedelta(days=7))

    def test_holidays_page(self):
        owner = User.objects.create_user("owner", password="pass12345", role=User.OWNER)
        self.client.force_login(owner)
        sub = create_subscription(self.member, self.plan, self.today)
        end = sub.end_date
        start = self.today + timedelta(days=1)
        r = self.client.post(reverse("plans:holidays"), {"name": "Tihar", "start_date": start,
                                                         "end_date": start + timedelta(days=2)})
        self.assertRedirects(r, reverse("plans:holidays"))
        sub.refresh_from_db()
        self.assertEqual(sub.end_date, end + timedelta(days=3))
        r = self.client.post(reverse("plans:holidays"), {"name": "Overlap", "start_date": start,
                                                         "end_date": start})
        self.assertContains(r, "overlap")
        self.assertContains(self.client.get(reverse("members:detail", args=[self.member.pk])), "Tihar")
        self.client.post(reverse("plans:holidays"), {"delete": Holiday.objects.get().pk})
        sub.refresh_from_db()
        self.assertEqual(sub.end_date, end)


class FakeZK:
    """Stands in for pyzk: keeps a user table, records set_user calls."""
    users = []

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

    def get_users(self):
        return list(self.users)

    templates = []  # (uid, fid, template)

    def set_user(self, uid=None, name="", privilege=0, password="", group_id="", user_id="", card=0):
        if privilege not in (0, 14):
            privilege = 0  # what pyzk + the K40 Pro really do with a "disabled" flag
        FakeZK.users = [u for u in self.users if u.user_id != user_id]
        FakeZK.users.append(SimpleNamespace(uid=uid or 99, name=name, privilege=privilege, password=password,
                                            group_id=group_id, user_id=user_id, card=card))

    def delete_user(self, uid=0, user_id=""):
        FakeZK.users = [u for u in self.users if u.uid != uid]
        FakeZK.templates = [t for t in self.templates if t[0] != uid]

    def get_templates(self):
        return [SimpleNamespace(uid=uid, fid=fid, valid=1, template=tpl) for uid, fid, tpl in self.templates]

    def save_user_template(self, user, fingers):
        FakeZK.templates += [(user.uid, f.fid, f.template) for f in fingers]

    @staticmethod
    def on_device(user_id):
        return {u.user_id: u for u in FakeZK.users}.get(str(user_id))


class CardAndDoorTest(Base):
    def test_normalize_card(self):
        self.assertEqual(normalize_card("0012345678"), "12345678")
        self.assertEqual(normalize_card(" 123,45678 "), "12345678")
        self.assertIsNone(normalize_card("abc"))
        self.assertIsNone(normalize_card("0"))
        self.assertIsNone(normalize_card("99999999999"))

    def test_card_gets_device_id_and_checks_in_at_kiosk(self):
        Member.objects.create(full_name="Other", gender="F", phone="9841000001", branch=self.branch, biometric_id=7)
        self.member.card_number = "4455667"
        self.member.save()
        self.assertEqual(self.member.biometric_id, 8)
        create_subscription(self.member, self.plan, self.today)
        owner = User.objects.create_user("owner", password="pass12345", role=User.OWNER)
        self.client.force_login(owner)
        r = self.client.post(reverse("attendance:check_in"), {"code": "0004455667"})
        self.assertEqual(r.json()["result"], "checkin")
        self.assertEqual(Attendance.objects.get().method, "card")

    def test_member_form_rejects_duplicate_card(self):
        from members.forms import MemberForm

        self.member.card_number = "555"
        self.member.save()
        data = {"full_name": "Sita", "gender": "F", "phone": "9841000002", "branch": self.branch.pk,
                "joined_date": self.today, "card_number": "000555"}
        form = MemberForm(data)
        self.assertFalse(form.is_valid())
        self.assertIn("card_number", form.errors)

    def test_push_enables_paid_blocks_expired_and_leaves_admins(self):
        from attendance.biometric import push_access

        dev = BiometricDevice.objects.create(branch=self.branch, ip="192.168.1.50")
        paid = self.member
        paid.card_number = "1001"
        paid.save()
        create_subscription(paid, self.plan, self.today)
        expired = Member.objects.create(full_name="Hari", gender="M", phone="9841000003", branch=self.branch,
                                        biometric_id=20)
        old = create_subscription(expired, self.plan, self.today - timedelta(days=90))
        old.end_date = self.today - timedelta(days=30)
        old.save()
        expired.refresh_status()
        admin_member = Member.objects.create(full_name="Owner", gender="M", phone="9841000004",
                                             branch=self.branch, biometric_id=500)
        FakeZK.users = [SimpleNamespace(uid=1, name="Owner", privilege=14, password="", group_id="", user_id="500",
                                        card=0),
                        SimpleNamespace(uid=2, name="Hari", privilege=0, password="", group_id="", user_id="20",
                                        card=0)]
        self.assertEqual(admin_member.can_check_in(), False)
        FakeZK.templates = [(2, 6, b"hari-finger")]
        self.assertEqual(push_access(dev, FakeZK), (0, 1, 1))
        self.assertEqual(FakeZK.on_device(500).privilege, 14)  # device admin untouched
        self.assertIsNone(FakeZK.on_device(20))  # expired -> removed from the device, door shut
        self.assertEqual(FakeZK.templates, [])
        from attendance.models import DeviceTemplate

        self.assertEqual(bytes(DeviceTemplate.objects.get(user_id=20, fid=6).template), b"hari-finger")  # kept
        self.assertEqual((FakeZK.on_device(paid.biometric_id).privilege, FakeZK.on_device(paid.biometric_id).card),
                         (0, 1001))
        self.assertEqual(push_access(dev, FakeZK), (0, 0, 0))  # already in sync

        create_subscription(expired, self.plan, self.today)  # Hari renews
        expired.refresh_status()
        self.assertEqual(push_access(dev, FakeZK), (1, 0, 0))
        hari = FakeZK.on_device(20)
        self.assertEqual(FakeZK.templates, [(hari.uid, 6, b"hari-finger")])  # same finger works again

        fr = Freeze.objects.create(member=paid, start_date=self.today, end_date=self.today + timedelta(days=3))
        fr.apply()  # on hold -> door shut
        push_access(dev, FakeZK)
        self.assertIsNone(FakeZK.on_device(paid.biometric_id))

    def test_devices_and_member_form_pages_render(self):
        owner = User.objects.create_user("owner", password="pass12345", role=User.OWNER)
        self.client.force_login(owner)
        self.assertContains(self.client.get(reverse("gymsettings:devices")), "Access card no.")
        self.assertContains(self.client.get(reverse("members:edit", args=[self.member.pk])), "Access card no.")
        self.assertContains(self.client.get(reverse("plans:list")), "Gym holidays")


class SendToDeviceTest(Base):
    def setUp(self):
        super().setUp()
        from trainers.models import Staff

        self.dev = BiometricDevice.objects.create(branch=self.branch, ip="192.168.1.50")
        self.staff = Staff.objects.create(branch=self.branch, name="Ram Trainer", phone="9841000009")
        FakeZK.users = []
        FakeZK.templates = []

    def test_member_and_staff_created_on_device_with_separate_id_ranges(self):
        from attendance.biometric import push_access, send_to_devices

        create_subscription(self.member, self.plan, self.today)
        self.member.refresh_status()
        self.assertEqual(send_to_devices(self.member, FakeZK), [(self.dev, None)])
        self.assertEqual(send_to_devices(self.staff, FakeZK), [(self.dev, None)])
        self.member.refresh_from_db()
        self.staff.refresh_from_db()
        self.assertEqual((self.member.biometric_id, self.staff.biometric_id), (1, 9001))
        by_id = {u.user_id: u for u in FakeZK.users}
        self.assertEqual((by_id["1"].name, by_id["1"].privilege), (self.member.full_name, 0))
        self.assertEqual((by_id["9001"].name, by_id["9001"].privilege), ("Ram Trainer", 0))

        # a card member gets the next member ID, not one after the staff's
        other = Member.objects.create(full_name="Gita", gender="F", phone="9841000010", branch=self.branch,
                                      card_number="777")
        self.assertEqual(other.biometric_id, 2)

        # staff who leave are shut out by the regular push
        self.staff.is_active = False
        self.staff.save()
        push_access(self.dev, FakeZK)
        self.assertIsNone(FakeZK.on_device(9001))

    def test_expired_member_is_not_left_on_device(self):
        from attendance.biometric import push_access

        self.member.biometric_id = 1
        self.member.save()
        FakeZK.users = [SimpleNamespace(uid=1, name="x", privilege=0, password="", group_id="", user_id="1", card=0)]
        self.assertEqual(push_access(self.dev, FakeZK), (0, 1, 0))  # no plan -> removed
        self.assertEqual(FakeZK.users, [])

    def test_staff_punch_goes_to_staff_attendance(self):
        from datetime import datetime

        from django.utils import timezone

        from attendance.biometric import sync_device
        from trainers.models import StaffAttendance

        self.staff.biometric_id = 9001
        self.staff.save()
        self.dev.last_sync = timezone.now() - timedelta(days=2)
        self.dev.save()
        y = self.today - timedelta(days=1)
        t0 = datetime(y.year, y.month, y.day, 6, 0)
        FakeZK.get_attendance = lambda self: [SimpleNamespace(user_id="9001", timestamp=t0),
                                              SimpleNamespace(user_id="9001", timestamp=t0 + timedelta(hours=8))]
        try:
            self.assertEqual(sync_device(self.dev, FakeZK), (1, 1, []))
        finally:
            del FakeZK.get_attendance
        a = StaffAttendance.objects.get(staff=self.staff)
        self.assertEqual(a.method, "bio")
        self.assertIsNotNone(a.check_out)

    def test_id_cannot_be_shared_and_buttons_work(self):
        from members.forms import MemberForm

        self.staff.biometric_id = 9001
        self.staff.save()
        form = MemberForm({"full_name": "Sita", "gender": "F", "phone": "9841000002", "branch": self.branch.pk,
                           "joined_date": self.today, "biometric_id": 9001})
        self.assertIn("biometric_id", form.errors)

        owner = User.objects.create_user("owner", password="pass12345", role=User.OWNER)
        self.client.force_login(owner)
        self.dev.is_active = False  # no reachable device in tests
        self.dev.save()
        r = self.client.post(reverse("members:send_to_device", args=[self.member.pk]), follow=True)
        self.assertContains(r, "no active door device")
        self.assertContains(r, "Send to door device")
        r = self.client.post(reverse("trainers:send_to_device", args=[self.staff.pk]), follow=True)
        self.assertContains(r, "Door device user ID <b>9001</b>")


class EnrollZK(FakeZK):
    """FakeZK that also answers remote enrolment."""
    enroll_ok = True
    enrolled = []

    def delete_user_template(self, uid=0, temp_id=0, user_id=""):
        return True

    def enroll_user(self, uid=0, temp_id=0, user_id=""):
        EnrollZK.enrolled.append((user_id, temp_id))
        if EnrollZK.enroll_ok:
            FakeZK.templates.append((uid, temp_id, b"new-finger"))
        return False  # the K40 Pro's reply makes pyzk return False even when the finger was registered

    def get_user_template(self, uid, temp_id=0, user_id=""):
        return SimpleNamespace(uid=uid, fid=temp_id, valid=1, template=b"x")


class EnrollTest(Base):
    def setUp(self):
        super().setUp()
        self.dev = BiometricDevice.objects.create(branch=self.branch, ip="192.168.1.50", name="Front door")
        FakeZK.users = []
        FakeZK.templates = []
        EnrollZK.enrolled = []
        EnrollZK.enroll_ok = True

    def test_enroll_creates_user_and_registers_finger(self):
        from attendance.biometric import start_enroll
        from attendance.models import EnrollJob

        create_subscription(self.member, self.plan, self.today)
        self.member.refresh_status()
        job = start_enroll(self.member, finger=3, zk_class=EnrollZK, background=False)
        self.assertEqual(job.status, EnrollJob.DONE, job.message)
        self.assertEqual(EnrollZK.enrolled, [("1", 3)])
        self.assertEqual(FakeZK.users[0].name, self.member.full_name)
        self.member.refresh_from_db()
        self.assertEqual(self.member.biometric_id, 1)

    def test_expired_member_enrolled_but_kept_off_the_door_until_renewal(self):
        from attendance.biometric import push_access, start_enroll
        from attendance.models import DeviceTemplate, EnrollJob

        job = start_enroll(self.member, zk_class=EnrollZK, background=False)  # no plan yet
        self.assertEqual(job.status, EnrollJob.DONE, job.message)
        self.assertIn("door stays shut", job.message)
        self.assertEqual(FakeZK.users, [])  # not on the device
        self.assertTrue(DeviceTemplate.objects.filter(user_id=1).exists())  # but the finger is saved
        create_subscription(self.member, self.plan, self.today)
        self.member.refresh_status()
        self.assertEqual(push_access(self.dev, EnrollZK), (1, 0, 0))
        self.assertEqual(FakeZK.templates, [(FakeZK.on_device(1).uid, 6, b"new-finger")])

    def test_failed_enroll_and_device_busy(self):
        from attendance.biometric import start_enroll
        from attendance.models import EnrollJob

        EnrollZK.enroll_ok = False
        job = start_enroll(self.member, zk_class=EnrollZK, background=False)
        self.assertEqual(job.status, EnrollJob.FAILED)
        self.assertIn("Try again", job.message)
        EnrollJob.objects.create(device=self.dev, member=self.member, status=EnrollJob.WAITING)
        with self.assertRaisesMessage(ValueError, "already enrolling"):
            start_enroll(self.member, zk_class=EnrollZK, background=False)

    def test_save_and_enroll_opens_popup(self):
        owner = User.objects.create_user("owner", password="pass12345", role=User.OWNER)
        self.client.force_login(owner)
        data = {"full_name": "Sita", "gender": "F", "phone": "9841000002", "branch": self.branch.pk,
                "joined_date": self.today, "enroll": "1", "plan": self.plan.pk}
        r = self.client.post(reverse("members:add"), data)
        self.assertTrue(r["Location"].endswith("?enroll=1"), r["Location"])
        page = self.client.get(r["Location"])
        self.assertContains(page, 'id="enrollModal"')
        self.assertContains(page, "reset(); modal.show(); start();")
        self.assertContains(self.client.get(reverse("members:add")), "Save &amp; enroll fingerprint")
        # the start endpoint answers JSON (device unreachable in tests -> job fails in the background)
        sita = Member.objects.get(full_name="Sita")
        self.dev.is_active = False
        self.dev.save()
        r = self.client.post(reverse("attendance:enroll", args=["member", sita.pk]), {"finger": "6"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("No active door device", r.json()["error"])


class RegistrationPlanTest(Base):
    """A new member must get a plan (or a custom duration) when registered; it counts from the chosen day."""

    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_user("desk", password="pass12345", role=User.OWNER))

    def data(self, **extra):
        return {"full_name": "Sita Rai", "gender": "F", "phone": "9841000009", "branch": self.branch.pk,
                "joined_date": self.today, **extra}

    def test_plan_is_required(self):
        r = self.client.post(reverse("members:add"), self.data())
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Choose a plan, or a custom duration")
        self.assertFalse(Member.objects.filter(full_name="Sita Rai").exists())

    def test_plan_counts_from_start_day_and_opens_the_door(self):
        start = self.today - timedelta(days=3)
        self.client.post(reverse("members:add"), self.data(plan=self.plan.pk, start_date=start))
        m = Member.objects.get(full_name="Sita Rai")
        sub = m.current_subscription
        self.assertEqual((sub.start_date, sub.end_date), (start, self.plan.end_date_for(start)))
        self.assertEqual(m.status, Member.ACTIVE)
        self.assertTrue(m.can_check_in())

    def test_custom_days_with_own_price(self):
        r = self.client.post(reverse("members:add"), self.data(plan="custom", custom_value=45, custom_unit="days",
                                                               custom_price="3000"))
        self.assertEqual(r.status_code, 302)
        m = Member.objects.get(full_name="Sita Rai")
        sub = m.current_subscription
        self.assertEqual(sub.start_date, self.today)  # empty start date = today
        self.assertEqual(sub.end_date, self.today + timedelta(days=44))
        self.assertEqual(sub.price, 3000)
        self.assertEqual(sub.final_amount, 3000 + 1000)  # + admission on the first plan
        self.assertEqual(m.status, Member.ACTIVE)
        # the custom duration is not offered as a plan anywhere
        self.assertTrue(sub.plan.is_custom)
        self.assertNotContains(self.client.get(reverse("plans:list")), "Custom 45 days")

    def test_custom_months_needs_duration_and_price(self):
        r = self.client.post(reverse("members:add"), self.data(plan="custom", custom_unit="months"))
        self.assertContains(r, "How many days or months?")
        self.assertContains(r, "Enter the price for this duration")
        self.client.post(reverse("members:add"), self.data(plan="custom", custom_value=2, custom_unit="months",
                                                           custom_price="4500"))
        from plans.models import add_months

        sub = Member.objects.get(full_name="Sita Rai").current_subscription
        self.assertEqual(sub.end_date, add_months(self.today, 2) - timedelta(days=1))
        self.assertEqual((sub.price, sub.plan.duration_label), (4500, "2 months"))

    def test_quote_previews_custom_duration_and_start(self):
        r = self.client.get(reverse("plans:quote"), {"plan": "custom", "custom_value": 10, "custom_unit": "days",
                                                     "custom_price": "800", "start": "2026-01-05"}).json()
        self.assertEqual((r["start"], r["end"], r["price"]), ("2026-01-05", "2026-01-14", "800"))

    def test_no_fingerprint_before_a_plan(self):
        BiometricDevice.objects.create(branch=self.branch, ip="192.168.1.50", name="Front door")
        r = self.client.post(reverse("attendance:enroll", args=["member", self.member.pk]))
        self.assertEqual(r.status_code, 400)
        self.assertIn("plan first", r.json()["error"])
