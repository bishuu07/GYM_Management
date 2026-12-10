import io

from django.conf import settings
from django.core.management import call_command
from django.db import transaction

from .db import use_tenant
from .models import Tenant, trial_end


def provision(slug, name, owner_username, owner_password, owner_email="", owner_phone="", monthly_fee=1500,
              trial_days=14, domain=""):
    """Create the registry row + a brand-new, migrated database with an owner login."""
    settings.TENANTS_DIR.mkdir(parents=True, exist_ok=True)
    with transaction.atomic(using="registry"):
        tenant = Tenant.objects.using("registry").create(
            slug=slug, name=name, domain=domain, owner_email=owner_email, owner_phone=owner_phone,
            owner_name=owner_username, monthly_fee=monthly_fee, trial_days=trial_days, paid_until=trial_end(trial_days))
    with use_tenant(tenant):
        call_command("migrate", interactive=False, verbosity=0, stdout=io.StringIO())
        from accounts.models import User
        from branches.models import Branch
        from gymsettings.models import GymSettings

        User.objects.create_superuser(owner_username, owner_email, owner_password, role=User.OWNER, phone=owner_phone)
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
