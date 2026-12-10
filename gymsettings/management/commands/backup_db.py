import sqlite3

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone


def make_backup():
    """Safe online copy of the SQLite DB using the sqlite backup API."""
    from pathlib import Path

    from django.db import connections

    db_name = Path(connections["default"].settings_dict["NAME"])
    folder = settings.BACKUP_DIR if db_name.stem == "db" else settings.BACKUP_DIR / db_name.stem
    folder.mkdir(parents=True, exist_ok=True)
    stamp = timezone.localtime().strftime("%Y-%m-%d_%H%M")
    target = folder / f"db_{stamp}.sqlite3"
    src = sqlite3.connect(db_name)
    dst = sqlite3.connect(target)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    # keep the latest 30 backups
    backups = sorted(folder.glob("db_*.sqlite3"))
    for old in backups[:-30]:
        old.unlink(missing_ok=True)
    return target


class Command(BaseCommand):
    help = "Create a dated backup of db.sqlite3 in the backups/ folder"

    def handle(self, *args, **options):
        path = make_backup()
        self.stdout.write(self.style.SUCCESS(f"Backup saved: {path}"))
