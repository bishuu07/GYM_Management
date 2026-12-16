"""Progressive Web App: install the gym system on a phone like an app, with an offline fallback page."""
import io
import json

from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import get_script_prefix, reverse
from PIL import Image, ImageDraw, ImageFont

from .models import GymSettings

CACHE_VERSION = "gym-v3"


def manifest(request):
    gym = GymSettings.load()
    root = get_script_prefix()  # "/" or "/g/<gym>/"
    return JsonResponse({
        "name": gym.name, "short_name": gym.name[:12], "description": gym.tagline,
        "start_url": reverse("reports:dashboard") + "?source=pwa", "scope": root, "display": "standalone",
        "background_color": "#0d0d0f", "theme_color": gym.primary_color,
        "icons": [{"src": reverse("pwa_icon", args=[s]), "sizes": f"{s}x{s}", "type": "image/png", "purpose": "any maskable"}
                  for s in (192, 512)],
        "shortcuts": [
            {"name": "Check-in", "url": reverse("attendance:kiosk")},
            {"name": "My membership", "url": reverse("members:portal")},
        ],
    }, content_type="application/manifest+json")


def service_worker(request):
    offline = reverse("offline")
    core = [static("css/theme.css"), static("js/main.js"), offline]
    js = f"""
const CACHE = "{CACHE_VERSION}";
const CORE = {json.dumps(core)};
self.addEventListener("install", e => {{ e.waitUntil(caches.open(CACHE).then(c => c.addAll(CORE)).then(() => self.skipWaiting())); }});
self.addEventListener("activate", e => {{ e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())); }});
self.addEventListener("fetch", e => {{
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin === location.origin && (url.pathname.startsWith("/static/") || url.pathname.startsWith("/media/"))) {{
    // static files: network first (so updates show immediately), cached copy when offline
    e.respondWith(fetch(req).then(res => {{
      if (res.ok) {{ const copy = res.clone(); caches.open(CACHE).then(c => c.put(req, copy)); }}
      return res;
    }}).catch(() => caches.match(req)));
    return;
  }}
  if (req.mode === "navigate") {{
    // pages: network first, offline page when the internet / LAN is down
    e.respondWith(fetch(req).catch(() => caches.match({json.dumps(offline)})));
  }}
}});
"""
    resp = HttpResponse(js, content_type="application/javascript")
    resp["Service-Worker-Allowed"] = "/"
    resp["Cache-Control"] = "no-cache"
    return resp


def offline(request):
    return render(request, "offline.html")


def icon(request, size):
    size = 512 if size > 256 else 192
    gym = GymSettings.load()
    img = Image.new("RGB", (size, size), gym.primary_color or "#ff3c00")
    try:
        if gym.logo:
            logo = Image.open(gym.logo.path).convert("RGBA")
            logo.thumbnail((int(size * 0.7), int(size * 0.7)))
            img.paste(logo, ((size - logo.width) // 2, (size - logo.height) // 2), logo)
        else:
            raise FileNotFoundError
    except Exception:
        d = ImageDraw.Draw(img)
        letter = (gym.name or "G")[:1].upper()
        try:
            font = ImageFont.truetype("arialbd.ttf", int(size * 0.6))
        except OSError:
            font = ImageFont.load_default()
        box = d.textbbox((0, 0), letter, font=font)
        d.text(((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1]), letter,
               fill="white", font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    resp = HttpResponse(buf.getvalue(), content_type="image/png")
    resp["Cache-Control"] = "max-age=86400"
    return resp
