import io
import re
import secrets

from django.conf import settings
from django.core.management import call_command
from django.db import transaction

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
    settings.TENANTS_DIR.mkdir(parents=True, exist_ok=True)
    with transaction.atomic(using="registry"):
        tenant = Tenant.objects.using("registry").create(
            slug=slug, name=name, domain=domain, owner_email=owner_email, owner_phone=owner_phone,
            owner_name=owner_name or owner_username, owner_username=owner_username, monthly_fee=monthly_fee, trial_days=trial_days, paid_until=trial_end(trial_days))
    with use_tenant(tenant):
        call_command("migrate", interactive=False, verbosity=0, stdout=io.StringIO())
        from accounts.models import User
        from branches.models import Branch
        from gymsettings.models import GymSettings

        User.objects.create_superuser(owner_username, owner_email, owner_password, role=User.OWNER, phone=owner_phone,
                                      first_name=(owner_name or "")[:150], must_change_password=must_change_password)
        Branch.objects.create(name="Main Branch", code=(slug.replace("-", "")[:3] or "GYM").upper())
        gym = GymSettings.load()
        gym.name, gym.email, gym.phone, gym.setup_complete = name, owner_email, owner_phone, True
        gym.save()
    return tenant


def migrate_all(stdout=None):
    done = []
    for t in Tenant.objects.using("registry").all():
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
