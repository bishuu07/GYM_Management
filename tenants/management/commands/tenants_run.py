from django.core.management import call_command
from django.core.management.base import BaseCommand

from tenants.db import use_tenant
from tenants.models import Tenant


class Command(BaseCommand):
    help = "SaaS: run a management command for every gym. Examples: tenants_run migrate | tenants_run run_daily"

    def add_arguments(self, parser):
        parser.add_argument("command")
        parser.add_argument("args", nargs="*")

    def handle(self, *args, **o):
        for t in Tenant.objects.using("registry").filter(is_active=True):
            self.stdout.write(f"== {t.slug}")
            with use_tenant(t):
                if o["command"] == "migrate":
                    call_command("migrate", interactive=False, verbosity=0)
                else:
                    call_command(o["command"], *o["args"])
        self.stdout.write(self.style.SUCCESS("Done."))
