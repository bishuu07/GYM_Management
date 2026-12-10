"""ZKTeco fingerprint / face device sync (uses the `pyzk` library over the LAN, default port 4370).

Enrol each member on the device with a numeric User ID, then put the same number in the member's
"Biometric device user ID" field. `python manage.py sync_biometric` (or the Sync button) pulls punches:
first punch of the day = check-in, a later punch = check-out.
"""
from datetime import timedelta

from django.utils import timezone

from members.models import Member

from .models import Attendance, BiometricDevice


def _zk(device, zk_class=None):
    if zk_class is None:
        from zk import ZK as zk_class  # pyzk
    return zk_class(device.ip, port=device.port, timeout=8, password=device.password or 0, force_udp=False,
                    ommit_ping=True)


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
    members = {m.biometric_id: m for m in Member.objects.exclude(biometric_id=None)}
    ins = outs = 0
    unknown = set()
    latest = since
    for rec in sorted(records, key=lambda r: r.timestamp):
        ts = rec.timestamp if timezone.is_aware(rec.timestamp) else timezone.make_aware(rec.timestamp)
        if ts <= since:
            continue
        latest = max(latest, ts)
        member = members.get(int(rec.user_id)) if str(rec.user_id).isdigit() else None
        if member is None:
            unknown.add(str(rec.user_id))
            continue
        day = timezone.localtime(ts).date()
        open_visit = Attendance.objects.filter(member=member, date=day, check_out__isnull=True).first()
        if open_visit and ts - open_visit.check_in > timedelta(minutes=10):
            open_visit.check_out = ts
            open_visit.save(update_fields=["check_out"])
            outs += 1
        elif not open_visit and not Attendance.objects.filter(member=member, date=day, check_in=ts).exists():
            Attendance.objects.create(member=member, branch=device.branch, date=day, check_in=ts, method="bio")
            ins += 1
    device.last_sync = latest
    device.last_result = f"{ins} in, {outs} out, {len(unknown)} unknown IDs"
    device.save(update_fields=["last_sync", "last_result"])
    return ins, outs, sorted(unknown)


def sync_all(zk_class=None):
    results = {}
    for d in BiometricDevice.objects.filter(is_active=True):
        try:
            results[d.name] = sync_device(d, zk_class)
        except Exception as exc:  # device off / unreachable
            d.last_result = f"Error: {exc}"[:200]
            d.save(update_fields=["last_result"])
            results[d.name] = str(exc)
    return results
