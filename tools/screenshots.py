"""Take marketing screenshots + build a demo video of the running app.

Usage (server must be running, demo data loaded):
    venv\\Scripts\\python manage.py runserver 8765
    venv\\Scripts\\python tools\\screenshots.py http://127.0.0.1:8765

Needs: pip install selenium imageio imageio-ffmpeg   (Microsoft Edge or Chrome installed)
Output: docs/screenshots/*.png and docs/demo.mp4 (+ docs/demo.gif)
"""
import sys
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.common.by import By

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765").rstrip("/")
OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

STAFF_PAGES = [
    ("01-dashboard", "/dashboard/", "Animated dashboard with live stats & charts"),
    ("02-members", "/members/", "Member list with filters, export & live search"),
    ("03-member-profile", "/members/{member}/", "Member profile: days-left ring, payments, plans, progress"),
    ("04-checkin-kiosk", "/attendance/kiosk/", "Check-in kiosk with QR scanner"),
    ("05-plans", "/plans/", "Membership plans & festival offers"),
    ("06-payments", "/payments/", "Payments & collection report"),
    ("07-dues", "/payments/dues/", "Due list with reminders"),
    ("08-classes", "/classes/", "Group class timetable with capacity"),
    ("09-workouts", "/workouts/", "Workout & diet plan builder"),
    ("10-shop", "/inventory/shop/", "Shop: supplements & stock"),
    ("11-lockers", "/inventory/lockers/", "Locker allocation"),
    ("12-leaderboard", "/challenges/", "Leaderboard, challenges & badges"),
    ("13-reports", "/dashboard/reports/profit/", "Profit & loss by Nepali month"),
    ("14-settings", "/setup/settings/", "Gym settings & feature switches"),
]


def driver(width=1440, height=900, mobile=False):
    opts = webdriver.EdgeOptions()
    opts.add_argument("--headless=new")
    opts.add_argument(f"--window-size={width},{height}")
    opts.add_argument("--hide-scrollbars")
    opts.add_argument("--force-device-scale-factor=1")
    if mobile:
        opts.add_experimental_option("mobileEmulation", {"deviceMetrics": {"width": width, "height": height, "pixelRatio": 2}})
    return webdriver.Edge(options=opts)


def login(d, user, pw):
    d.get(BASE + "/accounts/login/")
    d.find_element(By.NAME, "username").send_keys(user)
    d.find_element(By.NAME, "password").send_keys(pw)
    d.execute_script("document.querySelector('input[name=password]').form.submit()")
    time.sleep(1.5)


def shot(d, name, url, wait=2.2):
    d.get(BASE + url)
    time.sleep(wait)  # let AOS / GSAP / CountUp finish
    d.execute_script("document.querySelectorAll('[data-aos]').forEach(e=>e.classList.add('aos-animate'));"
                     "var l=document.getElementById('pageLoader'); if(l) l.remove();")
    time.sleep(0.6)
    path = OUT / f"{name}.png"
    d.save_screenshot(str(path))
    print("  ", path.name)
    return path


def main():
    shots = []
    d = driver()
    try:
        shots.append(shot(d, "00-website", "/", 3.5))
        shots.append(shot(d, "00-login", "/accounts/login/", 2))
        login(d, "admin", "admin123")
        d.get(BASE + "/members/?status=active")
        time.sleep(1)
        link = d.find_element(By.CSS_SELECTOR, "#memberRows tr").get_attribute("onclick")
        member = link.split("/members/")[1].split("/")[0]
        for name, url, _ in STAFF_PAGES:
            shots.append(shot(d, name, url.format(member=member)))
        d.execute_script("localStorage.setItem('gym-theme','light')")
        shots.append(shot(d, "15-dashboard-light", "/dashboard/"))
        d.execute_script("localStorage.setItem('gym-theme','dark')")
    finally:
        d.quit()

    m = driver(390, 844, mobile=True)
    try:
        login(m, "member", "member123")
        for name, url in [("20-portal-mobile", "/members/portal/"), ("21-portal-training", "/members/portal/training/"),
                          ("22-portal-classes", "/classes/my/"), ("23-portal-badges", "/challenges/my/")]:
            shots.append(shot(m, name, url))
    finally:
        m.quit()
    build_video(shots)


def build_video(shots):
    """Slideshow video (1280x800) with cross-fades + an animated GIF."""
    try:
        import imageio.v2 as imageio
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        print("pip install imageio imageio-ffmpeg numpy to build docs/demo.mp4")
        return
    W, H = 1280, 800
    captions = {n: c for n, _, c in STAFF_PAGES}
    captions.update({"00-website": "Public gym website", "00-login": "Animated login",
                     "15-dashboard-light": "Light mode", "20-portal-mobile": "Member portal on a phone",
                     "21-portal-training": "Member's workout & Nepali diet plan", "22-portal-classes": "Members book classes",
                     "23-portal-badges": "Badges & challenges"})
    try:
        font = ImageFont.truetype("arialbd.ttf", 30)
    except OSError:
        font = ImageFont.load_default()

    def frame(p):
        img = Image.open(p).convert("RGB")
        canvas = Image.new("RGB", (W, H), (13, 13, 15))
        img.thumbnail((W, H - 70))
        canvas.paste(img, ((W - img.width) // 2, 0))
        dr = ImageDraw.Draw(canvas)
        dr.rectangle([0, H - 70, W, H], fill=(255, 60, 0))
        dr.text((30, H - 52), captions.get(p.stem, p.stem), font=font, fill="white")
        return np.array(canvas)

    frames = [frame(p) for p in shots]
    fps = 24
    out = Path(OUT).parent / "demo.mp4"
    with imageio.get_writer(out, fps=fps, codec="libx264", quality=7, macro_block_size=8) as w:
        for i, f in enumerate(frames):
            for _ in range(fps * 2):  # hold 2 s
                w.append_data(f)
            if i + 1 < len(frames):
                nxt = frames[i + 1]
                for k in range(1, 12):  # cross-fade
                    a = k / 12
                    w.append_data((f * (1 - a) + nxt * a).astype("uint8"))
    print("video:", out)
    small = [Image.fromarray(f).resize((640, 400)) for f in frames]
    small[0].save(Path(OUT).parent / "demo.gif", save_all=True, append_images=small[1:], duration=1600, loop=0)
    print("gif:", Path(OUT).parent / "demo.gif")


if __name__ == "__main__":
    main()
