# Gym Management System – Nepal

A Django gym management system that can be set up for any gym in Nepal: a small local gym, a CrossFit box, a yoga studio, a multi-branch chain, or many gyms at once in SaaS mode.
Stack: Python, Django 5.2, SQLite, Bootstrap 5, vanilla JS (AOS, GSAP, Chart.js, CountUp, SweetAlert2, Typed.js, Lottie, html5-qrcode). All libraries are bundled locally, so it works offline.

![Demo](docs/demo.gif)

There's a 1-minute walkthrough video at `docs/demo.mp4`, and screenshots in `docs/screenshots/`.

## Features
**Core**
- **Setup:** a first-run setup wizard, and gym settings for branding, BS/AD dates, 13% VAT, PAN, grace days and freeze rules. There are 16 feature switches, and menus hide when a feature is off.
- **Members:** auto IDs, webcam photo, Province → District address, custom fields, and live search with skeleton loading. Also Excel/PDF export, Excel import, an ID card with QR, body tracking, freeze, transfer and a member portal.
- **Plans:** any duration, shift or gender. Includes coupons, festival offers, one-click renew and upgrade/downgrade with pro-rata credit.
- **Payments:** partial payments and dues, A4 and 80 mm receipts (amount in words in English **and correctly shaped Nepali**), refunds, daily cash closing, and eSewa/Khalti checkout.
- **Attendance & door:** a check-in kiosk (search, QR camera, USB QR/RFID card reader) that blocks expired members, plus a heatmap, peak hours and staff attendance. **ZKTeco door devices** (fingerprint, face or RFID card): punches become attendance, card numbers entered in the system are written to the device, and expired, on-hold or left members are disabled on the device so the door won't open for them.
- **Plans keep running, holidays don't count:** a plan runs every day whether the member comes or not. **Gym holidays** (Dashain, Tihar...) push back every plan that covers them, and **hold/freeze** gives back days a member told you they can't come.

**Training & community**
- **Workouts:** an exercise library (40 exercises), a day-wise workout builder, a **Nepali-food diet builder** (dal bhat, dhido, sattu…) and assignment to members.
- **Smart suggestions:** a workout and diet plan built from a member's goal, BMI, age and attendance. It's rule-based and runs offline.
- **Group classes:** a weekly timetable with capacity, booking, waitlist with auto-promotion, and attendance per class.
- **Leaderboard & challenges:** monthly top check-ins, challenges (check-ins, streak, weight lost, classes) and 11 badges.

**Business**
- **Trainers:** PT commission, salary and payslips.
- **Expenses and P&L:** expenses plus profit & loss by BS month or Nepal fiscal year.
- **Inventory:** equipment with maintenance reminders, a shop with stock, low-stock alerts and member "add to bill", and lockers with fees.
- **Notifications:** SMS (Sparrow), email and WhatsApp Cloud API, all using editable templates. There's also a festival calendar with auto greetings and offer codes, plus WhatsApp/Viber click-to-chat buttons.
- **Reports:** every report exports to Excel and PDF.

**Platform**
- **Public website:** choice of layouts, particles, typing effect, pricing cards, trainer flip cards, class timetable, gallery, BMI calculator and lead capture.
- **REST API** (`/api/v1/`, token auth) for a future Android app: members, plans, payments, check-in, classes and `/me/`.
- **PWA:** installable on phones, with an offline page.
- **Multi-vendor (SaaS) mode:** one installation serves many gyms. The super admin adds gyms and the system generates each owner's login, which the owner must change on first login. Each gym has its own subdomain, database and upload folder, and the platform bills owners monthly.
- **Every gym's website looks different:** 4 layouts, colour presets or custom colours, a heading font, light or dark mode, and section order. Photo **gallery albums** can be shared by link.
- **Security & Nepali support:** six roles, login lockout, activity log, soft delete, daily backups with restore, Nepali UI and a BS date picker on every date field.

## Install (Windows)
```bat
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env        &REM then put a long random SECRET_KEY in .env
python manage.py migrate
python manage.py load_demo_data   &REM optional demo gym
python manage.py runserver
```
Open http://127.0.0.1:8000. The demo logins are:
- `admin / admin123` (owner)
- `reception / reception123`
- `member / member123` (member portal)

## Run at the gym (offline)
- Run `create_shortcut.bat` once. It creates a **Gym System** icon on the desktop that starts `start_gym.bat`.
- Schedule `run_daily.bat` in Task Scheduler. It sends reminders, birthday and festival greetings, maintenance and stock alerts, and makes a backup.
- If you have a ZKTeco door device, schedule `manage.py sync_biometric` every 5-10 minutes. It pulls punches and pushes who may open the door. Renewals and holds also update the door within seconds while the app is running.

See **[docs/DEPLOY.md](docs/DEPLOY.md)** for PythonAnywhere, Render, a VPS and SaaS mode.

## Useful commands
| Command | What it does |
|---|---|
| `load_demo_data` | Demo gym with members, payments, classes, shop, challenges |
| `run_daily` | Reminders, statuses, festival greetings, alerts, backup |
| `sync_biometric` | Pull fingerprint punches into attendance |
| `backup_db` | Dated SQLite backup |
| `fetch_assets` | Download CSS/JS/fonts into `static/vendor` (offline mode) |
| `build_lottie` | Regenerate the Lottie animations |
| `er_diagram` | Write `docs/er-diagram.md` (Mermaid) and `docs/schema.dbml` |
| `create_tenant` / `tenants_run` | SaaS: add a gym, or run a command for every gym |
| `python tools/screenshots.py` | Screenshots and demo video (needs a running server) |

## Docs
- [ER diagram](docs/er-diagram.md) (paste `docs/schema.dbml` into dbdiagram.io)
- [Deployment guide](docs/DEPLOY.md)
- [Gym owner interview guide](docs/gym-owner-interview.md)

## Tests
```bat
python manage.py test reports
```
41 tests cover:
- billing maths, expiry and freeze logic, check-in rules and roles
- classes and waitlist; shop, lockers and charges
- smart suggestions, challenges, REST API, PWA, BS calendar
- biometric sync with a simulated device
- SaaS tenant isolation
- page smoke tests
