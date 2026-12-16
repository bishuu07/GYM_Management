import re
import urllib.request
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from gymsettings.assets import ASSETS, EXTRA

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"


def download(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


class Command(BaseCommand):
    help = "Download all CSS/JS libraries + Google Fonts into static/vendor so the system works with no internet"

    def handle(self, *args, **options):
        root = Path(settings.BASE_DIR) / "static" / "vendor"
        for key, (url, rel) in ASSETS.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            data = download(url)
            if key == "fonts_css":
                data = self._localise_fonts(data.decode(), target.parent).encode()
            elif rel.endswith((".js", ".css")):
                # .map files are not downloaded; a dangling reference breaks collectstatic in production.
                data = re.sub(rb"/[/*][#@] sourceMappingURL=[^\s*]+( \*/)?", b"", data)
            target.write_bytes(data)
            self.stdout.write(f"  {rel} ({len(data) // 1024} KB)")
        for rel, url in EXTRA.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(download(url))
            self.stdout.write(f"  {rel}")
        self.stdout.write(self.style.SUCCESS("All assets saved to static/vendor - the app now works offline."))

    def _localise_fonts(self, css, folder):
        """Download every font file referenced by the Google Fonts CSS and point the CSS at local copies."""
        def repl(m):
            url = m.group(1)
            name = re.sub(r"[^A-Za-z0-9_.-]", "_", url.split("/")[-1])
            (folder / name).write_bytes(download(url))
            return f"url({name})"

        return re.sub(r"url\((https://fonts\.gstatic\.com/[^)]+)\)", repl, css)
