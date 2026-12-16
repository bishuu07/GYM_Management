import io
import re
import secrets

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from django.db import transaction
from django.utils import timezone

from .db import use_tenant
from .models import Tenant, trial_end


PASSWORD_CHARS = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/l/I look-alikes


def generate_password(length=10):
    """Readable temporary password, e.g. "Kp7x-Hq4m-Zr". The owner must change it on first login."""
    raw = "".join(secrets.choice(PASSWORD_CHARS) for _ in range(length))
    return "-".join(raw[i:i + 4] for i in range(0, length, 4))


def suggest_username(slug):
    return (re.sub(r"[^a-z0-9]", "", slug.lower())[:20] or "gym") + "_admin"


def provision(slug, name, owner_username, owner_password, owner_email="", owner_phone="", monthly_fee=1500,
              trial_days=14, domain="", owner_name="", must_change_password=False):
    """Create the registry row + a brand-new, migrated database with an owner login."""
    with transaction.atomic(using="registry"):
        tenant = Tenant.objects.using("registry").create(
            slug=slug, name=name, domain=domain, owner_email=owner_email, owner_phone=owner_phone,
            owner_name=owner_name or owner_username, owner_username=owner_username, monthly_fee=monthly_fee,
            trial_days=trial_days, paid_until=trial_end(trial_days), approved_at=timezone.now())
    _build_database(tenant, owner_password, must_change_password=must_change_password)
    return tenant


def register(slug, name, owner_username, owner_password, owner_name="", owner_email="", owner_phone="",
             address="", note=""):
    """Public sign-up: only a pending registry row. No database or login exists until approve()."""
    return Tenant.objects.using("registry").create(
        slug=slug, name=name, owner_name=owner_name or owner_username, owner_username=owner_username,
        owner_email=owner_email, owner_phone=owner_phone, address=address, note=note, status=Tenant.PENDING,
        pending_password=make_password(owner_password), is_active=False,
        monthly_fee=settings.SAAS_MONTHLY_FEE, trial_days=settings.SAAS_TRIAL_DAYS)


def approve(tenant, monthly_fee=None, trial_days=None):
    """Super admin accepts a pending gym: build its database with the password the owner chose.
    The free trial starts today, not on the day they registered."""
    if not tenant.is_pending:
        raise ValueError(f"{tenant.name} is already approved.")
    if monthly_fee is not None:
        tenant.monthly_fee = monthly_fee
    if trial_days is not None:
        tenant.trial_days = trial_days
    if tenant.db_path.exists():  # left over from an approval that crashed half-way; nothing real in it yet
        tenant.db_path.unlink()
    _build_database(tenant, password_hash=tenant.pending_password)
    tenant.status, tenant.pending_password, tenant.is_active = Tenant.APPROVED, "", True
    tenant.paid_until, tenant.approved_at = trial_end(tenant.trial_days), timezone.now()
    tenant.save(using="registry")
    return tenant


def reject(tenant):
    """Super admin declines a pending gym. Nothing was built for it, so the row is simply removed
    (which also frees the web address)."""
    if not tenant.is_pending:
        raise ValueError(f"{tenant.name} is already approved - suspend it instead.")
    tenant.delete(using="registry")


def _build_database(tenant, owner_password=None, password_hash=None, must_change_password=False):
    settings.TENANTS_DIR.mkdir(parents=True, exist_ok=True)
    slug, name = tenant.slug, tenant.name
    owner_username, owner_email, owner_phone = tenant.owner_username, tenant.owner_email, tenant.owner_phone
    owner_name = tenant.owner_name
    with use_tenant(tenant):
        call_command("migrate", interactive=False, verbosity=0, stdout=io.StringIO())
        from accounts.models import User
        from branches.models import Branch
        from gymsettings.models import GymSettings

        owner = User.objects.create_superuser(owner_username, owner_email, owner_password, role=User.OWNER,
                                              phone=owner_phone, first_name=(owner_name or "")[:150],
                                              must_change_password=must_change_password)
        if password_hash:
            owner.password = password_hash
            owner.save(update_fields=["password"])
        Branch.objects.create(name="Main Branch", code=(slug.replace("-", "")[:3] or "GYM").upper())
        gym = GymSettings.load()
        gym.name, gym.email, gym.phone, gym.setup_complete = name, owner_email, owner_phone, True
        gym.save()


def migrate_all(stdout=None):
    done = []
    for t in Tenant.objects.using("registry").filter(status=Tenant.APPROVED):
        with use_tenant(t):
            call_command("migrate", interactive=False, verbosity=0, stdout=stdout or io.StringIO())
        done.append(t.slug)
    return done


def owner_of(tenant):
    """The gym owner's login inside the tenant database (call inside use_tenant)."""
    from accounts.models import User

    qs = User.objects.filter(is_active=True)
    return ((tenant.owner_username and qs.filter(username=tenant.owner_username).first())
            or qs.filter(role=User.OWNER, is_superuser=True).order_by("pk").first())


def reset_owner_password(tenant):
    """Super admin: give the owner a new temporary password. Returns (username, password)."""
    password = generate_password()
    with use_tenant(tenant):
        from accounts.models import LoginAttempt

        user = owner_of(tenant)
        if user is None:
            raise ValueError("This gym has no owner account.")
        user.set_password(password)
        user.must_change_password = True
        user.save(update_fields=["password", "must_change_password"])
        LoginAttempt.objects.filter(identifier=user.username.lower()).delete()  # unlock
        username = user.username
    if tenant.owner_username != username:
        tenant.owner_username = username
        tenant.save(update_fields=["owner_username"])
    return username, password


def gym_stats(tenant):
    """Headline numbers from inside one gym's own database, for the platform dashboard.
    Only totals leave the gym - never member names or details."""
    from datetime import date
    from decimal import Decimal

    from django.db.models import Q, Sum

    empty = {"members": 0, "active_members": 0, "income_month": Decimal(0), "income_total": Decimal(0),
             "expenses_month": Decimal(0), "ok": False}
    if tenant.is_pending or not tenant.db_path.exists():
        return empty
    try:
        with use_tenant(tenant):
            from expenses.models import Expense
            from members.models import Member
            from payments.models import Payment

            first = date.today().replace(day=1)
            money = Sum("amount", filter=Q(kind="payment")) - Sum("amount", filter=Q(kind="refund"), default=0)
            payments = Payment.objects.filter(is_deleted=False)
            month = payments.filter(date__gte=first).aggregate(v=money)["v"] or Decimal(0)
            total = payments.aggregate(v=money)["v"] or Decimal(0)
            return {
                "members": Member.objects.count(),
                "active_members": Member.objects.filter(status=Member.ACTIVE).count(),
                "income_month": month, "income_total": total,
                "expenses_month": Expense.objects.filter(date__gte=first).aggregate(v=Sum("amount"))["v"] or Decimal(0),
                "ok": True,
            }
    except Exception:  # a damaged or half-migrated gym must not take the whole dashboard down
        return empty
