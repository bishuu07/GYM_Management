"""ZKTeco door device sync (fingerprint / face / RFID card; uses the `pyzk` library over the LAN, port 4370).

Two directions, both run by `python manage.py sync_biometric` (or the Sync button):

* pull  - punches become attendance: first punch of the day = check-in, a later punch = check-out.
* push  - the device is told who may open the door. Members with a valid plan (or in the grace period) are on
          the device; expired, frozen (on hold), not-yet-started, left or deleted members are REMOVED from it,
          so the door stays shut for them (ZKTeco firmware ignores a "disabled" flag - tested on a K40 Pro).
          Their fingerprints are backed up first (DeviceTemplate) and written back when they renew, so nobody
          enrols twice. Card numbers entered in the system are written to the device, so a member can get a
          card without being enrolled on the machine first. Device admins are never touched.

Each member / staff is matched to the device by "Biometric device user ID" (the device's User ID).
Members are numbered from 1, staff from 9001, so the two never clash. Staff punches go to staff attendance;
active staff can always open the door, inactive staff are disabled.
"""
import queue
import threading
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from members.models import Member

from .models import Attendance, BiometricDevice


def _zk(device, zk_class=None):
    if zk_class is None:
        from zk import ZK as zk_class  # pyzk
    return zk_class(device.ip, port=device.port, timeout=8, password=device.password or 0, force_udp=False,
                    ommit_ping=True)


STAFF_ID_START = 9001


def next_device_user_id(staff=False):
    """Next free device User ID: members count up from 1, staff from 9001."""
    from trainers.models import Staff

    used = set(Member.all_objects.exclude(biometric_id=None).values_list("biometric_id", flat=True))
    used |= set(Staff.objects.exclude(biometric_id=None).values_list("biometric_id", flat=True))
    pool = [i for i in used if (i >= STAFF_ID_START) == staff]
    n = max(pool, default=(STAFF_ID_START if staff else 1) - 1) + 1
    while n in used:
        n += 1
    return n


def _record_punch(model, owner, ts, **extra):
    """First punch of the day = check-in, a punch 10+ minutes later = check-out. Returns "in", "out" or None."""
    day = timezone.localtime(ts).date()
    open_visit = model.objects.filter(date=day, check_out__isnull=True, **owner).first()
    if open_visit:
        if ts - open_visit.check_in > timedelta(minutes=10):
            open_visit.check_out = ts
            open_visit.save(update_fields=["check_out"])
            return "out"
        return None
    if model.objects.filter(date=day, check_in=ts, **owner).exists():
        return None
    model.objects.create(date=day, check_in=ts, **owner, **extra)
    return "in"


def sync_device(device, zk_class=None, clear_after=False):
    """Returns (checkins, checkouts, unknown_user_ids)."""
    conn = _zk(device, zk_class).connect()
    try:
        conn.disable_device()
        records = conn.get_attendance()
        if clear_after:
            conn.clear_attendance()
    finally:
        try:
            conn.enable_device()
        finally:
            conn.disconnect()

    since = device.last_sync or (timezone.now() - timedelta(days=1))
    from trainers.models import Staff, StaffAttendance

    members = {m.biometric_id: m for m in Member.objects.exclude(biometric_id=None)}
    staff = {st.biometric_id: st for st in Staff.objects.exclude(biometric_id=None)}
    ins = outs = 0
    unknown = set()
    latest = since
    for rec in sorted(records, key=lambda r: r.timestamp):
        ts = rec.timestamp if timezone.is_aware(rec.timestamp) else timezone.make_aware(rec.timestamp)
        if ts <= since:
            continue
        latest = max(latest, ts)
        uid = int(rec.user_id) if str(rec.user_id).isdigit() else None
        if uid in members:
            done = _record_punch(Attendance, {"member": members[uid]}, ts, branch=device.branch, method="bio")
        elif uid in staff:
            done = _record_punch(StaffAttendance, {"staff": staff[uid]}, ts, method="bio")
        else:
            unknown.add(str(rec.user_id))
            continue
        ins += done == "in"
        outs += done == "out"
    device.last_sync = latest
    device.last_result = f"{ins} in, {outs} out, {len(unknown)} unknown IDs"
    device.save(update_fields=["last_sync", "last_result"])
    return ins, outs, sorted(unknown)


def sync_all(zk_class=None):
    results = {}
    for d in BiometricDevice.objects.filter(is_active=True):
        try:
            ins, outs, unknown = sync_device(d, zk_class)
            on, off, added = push_access(d, zk_class)
            d.last_result = (f"{ins} in, {outs} out, {len(unknown)} unknown IDs; door: {on} enabled, "
                             f"{off} blocked, {added} cards added")[:200]
            d.save(update_fields=["last_result"])
            results[d.name] = d.last_result
        except Exception as exc:  # device off / unreachable
            d.last_result = f"Error: {exc}"[:200]
            d.save(update_fields=["last_result"])
            results[d.name] = str(exc)
    return results


def _is_device_admin(u):
    return u.privilege not in (0, 1)  # 14 = admin, 2/6 = enroller etc.


def door_access(members):
    """[(device user ID, name, card or None, allowed)] - decided from the database, no network."""
    return [(str(m.biometric_id), m.full_name, int(m.card_number) if m.card_number else None,
             not m.is_deleted and m.status != Member.LEFT and m.can_check_in())
            for m in members if m.biometric_id]


def staff_access(staff):
    """Active staff may always open the door; inactive (left) staff are removed."""
    return [(str(s.biometric_id), s.name, None, s.is_active) for s in staff if s.biometric_id]


def backup_templates(conn, users):
    """Copy the fingerprints of these device users into the database. Returns how many were saved."""
    from .models import DeviceTemplate

    by_uid = {u.uid: u for u in users if str(u.user_id).isdigit()}
    if not by_uid:
        return 0
    saved = 0
    for t in conn.get_templates():
        u = by_uid.get(t.uid)
        if u is None or not t.template:
            continue
        DeviceTemplate.objects.update_or_create(user_id=int(u.user_id), fid=t.fid,
                                                defaults={"valid": t.valid, "template": bytes(t.template)})
        saved += 1
    return saved


def _restore_templates(conn, user):
    """Write the backed-up fingerprints of this device user back onto the device. Returns how many."""
    from zk.finger import Finger

    from .models import DeviceTemplate

    rows = list(DeviceTemplate.objects.filter(user_id=int(user.user_id)))
    if rows:
        conn.save_user_template(user, [Finger(user.uid, r.fid, r.valid, bytes(r.template)) for r in rows])
    return len(rows)


def write_access(device, access, zk_class=None, create=False):
    """Make the device match `access`. Returns (enabled, disabled, added):
    enabled  = put back on the device (with their saved fingerprints), e.g. after a renewal
    disabled = removed from the device (fingerprints backed up first), e.g. expired / frozen / left
    added    = new on the device with an access card
    create=True puts people on the device even when they may not open the door yet (to enrol a finger)."""
    from zk.user import User as ZKUser

    from .models import DeviceTemplate

    conn = _zk(device, zk_class).connect()
    enabled = disabled = added = 0
    try:
        conn.disable_device()
        users = conn.get_users()
        on_device = {str(u.user_id): u for u in users}
        next_uid = max((u.uid for u in users), default=0) + 1
        backed_up = set(DeviceTemplate.objects.values_list("user_id", flat=True).distinct())
        to_remove = []
        for user_id, name, card, allow in access:
            u = on_device.get(user_id)
            if u is not None and _is_device_admin(u):
                continue
            if not allow and not create:
                if u is not None:
                    to_remove.append(u)
                continue
            card = card or (u.card if u else 0) or 0
            if u is None:
                has_finger = int(user_id) in backed_up
                if not (create or card or has_finger):
                    continue  # nothing to give them on the device yet (enrol a finger first)
                u = ZKUser(next_uid, name[:24], 0, "", "", user_id, card)
                next_uid += 1
                conn.set_user(uid=u.uid, name=u.name, privilege=0, password="", group_id="", user_id=user_id,
                              card=card)
                if has_finger:
                    _restore_templates(conn, u)
                if allow:
                    if has_finger:
                        enabled += 1
                    else:
                        added += 1
            elif u.privilege != 0 or (u.card or 0) != card:
                conn.set_user(uid=u.uid, name=(u.name or name)[:24], privilege=0, password=u.password or "",
                              group_id=u.group_id or "", user_id=user_id, card=card)
        if to_remove:
            backup_templates(conn, to_remove)  # never lose a finger: back up, then remove
            for u in to_remove:
                conn.delete_user(uid=u.uid)
                disabled += 1
    finally:
        try:
            conn.enable_device()
        finally:
            conn.disconnect()
    return enabled, disabled, added


def push_access(device, zk_class=None, members=None):
    """Enable / disable every member (and staff) on the door device to match their membership."""
    access = []
    if members is None:
        from trainers.models import Staff

        members = Member.all_objects.exclude(biometric_id=None)
        access = staff_access(Staff.objects.exclude(biometric_id=None))
    return write_access(device, door_access(members) + access, zk_class)


def send_to_devices(person, zk_class=None):
    """Create / update one member or staff on every active door device right now, giving them a device
    User ID first if they have none. Returns [(device, error or None)]."""
    from trainers.models import Staff

    is_staff = isinstance(person, Staff)
    if not person.biometric_id:
        person.biometric_id = next_device_user_id(staff=is_staff)
        type(person).objects.filter(pk=person.pk).update(biometric_id=person.biometric_id)
    access = staff_access([person]) if is_staff else door_access([person])
    results = []
    for d in BiometricDevice.objects.filter(is_active=True):
        try:
            write_access(d, access, zk_class, create=True)
            results.append((d, None))
        except Exception as exc:  # device off / unreachable
            results.append((d, str(exc)))
    return results


# One background worker so a renewal / hold at the counter opens or shuts the door within seconds,
# without making the receptionist wait for the device (and never two connections to a device at once).
_queue = queue.Queue()
_worker = None
_worker_lock = threading.Lock()


def _push(devices, access):
    for d in devices:
        try:
            write_access(d, access)
        except Exception:  # device off - the scheduled sync_biometric will catch up
            pass


def _work():
    from django.db import connections

    while True:
        devices, access, tenant = _queue.get()
        try:
            if tenant is None:
                _push(devices, access)
            else:
                from tenants.db import use_tenant

                with use_tenant(tenant):
                    _push(devices, access)
        finally:
            connections.close_all()
            _queue.task_done()


def queue_push(person):
    """Called when a member's status (or a staff's active flag) changes. No-op when the gym has no door device."""
    global _worker
    if not person.biometric_id or getattr(settings, "BIOMETRIC_LIVE_PUSH", True) is False:
        return
    devices = list(BiometricDevice.objects.filter(is_active=True))
    if not devices:
        return
    from trainers.models import Staff

    from tenants.db import current_tenant

    _queue.put((devices, staff_access([person]) if isinstance(person, Staff) else door_access([person]),
                current_tenant()))
    with _worker_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="door-push", daemon=True)
            _worker.start()


# ---------------- remote fingerprint enrolment ----------------
# "Save & enroll fingerprint": the device shows its "place finger" screen for this person, they press the same
# finger 3 times, the device confirms. Runs in a background thread; the page polls the EnrollJob row.

def device_for(person):
    """The door device in the person's branch, else any active one."""
    qs = BiometricDevice.objects.filter(is_active=True)
    return qs.filter(branch_id=person.branch_id).first() or qs.first()


def start_enroll(person, finger=6, device=None, zk_class=None, background=True):
    """Create an EnrollJob and run it. Returns the job (or raises ValueError with a message for the user)."""
    from trainers.models import Staff

    from .models import EnrollJob

    device = device or device_for(person)
    if device is None:
        raise ValueError("No active door device. Add one in Settings → Biometric devices.")
    busy = EnrollJob.objects.filter(device=device, status__in=[EnrollJob.STARTING, EnrollJob.WAITING])
    if any(not j.is_stale for j in busy):
        raise ValueError(f"{device.name} is already enrolling someone. Finish that first (or wait a minute).")
    busy.update(status=EnrollJob.FAILED, message="Interrupted", finished_at=timezone.now())
    is_staff = isinstance(person, Staff)
    if not person.biometric_id:
        person.biometric_id = next_device_user_id(staff=is_staff)
        type(person).objects.filter(pk=person.pk).update(biometric_id=person.biometric_id)
    job = EnrollJob.objects.create(device=device, finger=finger, **{"staff" if is_staff else "member": person})
    if not background:
        _run_enroll(job.pk, zk_class)
        job.refresh_from_db()
        return job
    from tenants.db import current_tenant

    threading.Thread(target=_run_enroll_in_tenant, args=(job.pk, current_tenant(), zk_class),
                     name=f"enroll-{job.pk}", daemon=True).start()
    return job


def _run_enroll_in_tenant(job_pk, tenant, zk_class):
    from django.db import connections

    try:
        if tenant is None:
            _run_enroll(job_pk, zk_class)
        else:
            from tenants.db import use_tenant

            with use_tenant(tenant):
                _run_enroll(job_pk, zk_class)
    finally:
        connections.close_all()


def _run_enroll(job_pk, zk_class=None):
    from .models import EnrollJob

    job = EnrollJob.objects.select_related("device", "member", "staff").get(pk=job_pk)
    person, device = job.person, job.device
    user_id = str(person.biometric_id)

    def finish(status, message):
        job.status, job.message, job.finished_at = status, message[:250], timezone.now()
        job.save(update_fields=["status", "message", "finished_at"])

    try:
        # 1. make sure the person exists on the device (name + door access), even if their plan has expired
        access = staff_access([person]) if job.staff_id else door_access([person])
        write_access(device, access, zk_class, create=True)

        conn = _zk(device, zk_class).connect()
        try:
            u = next((x for x in conn.get_users() if str(x.user_id) == user_id), None)
            if u is None:
                return finish(EnrollJob.FAILED, f"User ID {user_id} could not be created on {device.name}.")
            try:  # re-enrolling the same finger replaces it
                conn.delete_user_template(uid=u.uid, temp_id=job.finger)
            except Exception:
                pass
            # 2. the device now shows "place finger"; enroll_user blocks until 3 presses, a timeout or a failure
            job.status = EnrollJob.WAITING
            job.save(update_fields=["status"])
            enroll_error = None
            try:
                conn.enroll_user(uid=u.uid, temp_id=job.finger, user_id=user_id)
            except Exception as exc:  # the reply format differs between firmwares; the template check decides
                enroll_error = exc
        finally:
            try:
                conn.enable_device()
            except Exception:
                pass
            finally:
                try:
                    conn.disconnect()
                except Exception:
                    pass
        # 3. the device's own template list is the truth (enroll_user's return value is not, on some firmware);
        #    checked over a fresh connection because a failed enroll_user can leave the old one mid-reply
        allowed = access[0][3]
        conn = _zk(device, zk_class).connect()
        try:
            ok = any(t.uid == u.uid and t.fid == job.finger for t in conn.get_templates())
            if ok:
                backup_templates(conn, [u])
                if not allowed:
                    conn.delete_user(uid=u.uid)  # finger saved in the system; door stays shut until renewal
        finally:
            conn.disconnect()
        if not ok:
            if enroll_error is not None and "timed out" not in str(enroll_error).lower():
                raise enroll_error
            return finish(EnrollJob.FAILED, "Not registered: no finger placed in time, the 3 presses did not match, "
                                            "or this finger is already registered to someone else. Try again.")
        if not allowed:
            return finish(EnrollJob.DONE, f"Fingerprint saved as user ID {user_id}. The door stays shut until "
                                          "the plan is renewed, then opens automatically.")
        # 4. copy the fingerprint to the other door devices (if the gym has more than one)
        copied = _copy_to_other_devices(access, exclude=device, zk_class=zk_class)
        finish(EnrollJob.DONE, f"Fingerprint registered on {device.name} as user ID {user_id}"
                               + (f" and copied to {copied}." if copied else "."))
    except Exception as exc:  # unreachable device, socket timeout, unsupported command...
        msg = str(exc)
        if "timed out" in msg.lower():
            msg = "No finger was placed on the device in time."
        finish(EnrollJob.FAILED, f"{device.name}: {msg}")


def _copy_to_other_devices(access, exclude, zk_class=None):
    names = []
    for d in BiometricDevice.objects.filter(is_active=True).exclude(pk=exclude.pk):
        try:
            write_access(d, access, zk_class)
            names.append(d.name)
        except Exception:  # best effort; the next sync tries again
            pass
    return ", ".join(names)
