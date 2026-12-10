from django.core.management.base import BaseCommand

from attendance.biometric import sync_all


class Command(BaseCommand):
    help = "Pull punches from all ZKTeco biometric devices into attendance (schedule every 5-15 min)"

    def handle(self, *args, **options):
        for name, result in sync_all().items():
            self.stdout.write(f"{name}: {result}")
