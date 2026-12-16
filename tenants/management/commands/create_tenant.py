from django.core.management.base import BaseCommand, CommandError

from tenants.models import Tenant
from tenants.services import generate_password, provision


class Command(BaseCommand):
    help = "SaaS: create a new gym (own database + owner login). Example: create_tenant powerhouse \"Power House\" --owner ram --password secret123"

    def add_arguments(self, parser):
        parser.add_argument("slug")
        parser.add_argument("name")
        parser.add_argument("--owner", required=True)
        parser.add_argument("--password", default="", help="Leave out to generate one (owner must change it)")
        parser.add_argument("--email", default="")
        parser.add_argument("--phone", default="")
        parser.add_argument("--fee", type=float, default=1500)
        parser.add_argument("--trial", type=int, default=14)
        parser.add_argument("--domain", default="")

    def handle(self, *args, **o):
        if Tenant.objects.using("registry").filter(slug=o["slug"]).exists():
            raise CommandError("That slug is taken.")
        password = o["password"] or generate_password()
        t = provision(o["slug"], o["name"], o["owner"], password, o["email"], o["phone"], o["fee"], o["trial"], o["domain"],
                      must_change_password=not o["password"])
        self.stdout.write(self.style.SUCCESS(f"Created {t.name}: {t.url()}  (trial until {t.paid_until})"))
        if not o["password"]:
            self.stdout.write(f"Owner login: {o['owner']} / {password}  (must be changed on first login)")
