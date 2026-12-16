# Deployment guide

There are three ways to run the system. Pick one.

## A. On the gym's own PC (offline, LAN)
1. Install Python 3.12, copy this folder to the PC, then run:
   ```bat
   python -m venv venv
   venv\Scripts\pip install -r requirements.txt
   copy .env.example .env
   venv\Scripts\python manage.py migrate
   ```
2. Run `create_shortcut.bat` once. It puts a **Gym System** icon on the desktop that starts `start_gym.bat`.
3. In `.env`, set `DEBUG=False` and add the PC's LAN IP to `ALLOWED_HOSTS` (e.g. `localhost,127.0.0.1,192.168.1.10`). Phones and the reception tablet can then open `http://192.168.1.10:8000`.
4. Schedule these in Windows Task Scheduler:
   - `run_daily.bat`, daily at 6 AM. It sends reminders, refreshes statuses and makes a backup.
   - `venv\Scripts\python.exe manage.py sync_biometric`, every 10 minutes, only if you have a ZKTeco device.
5. All CSS/JS/fonts are already in `static/vendor`, so no internet is needed. If you ever update the library versions, run `manage.py fetch_assets` to download them again.

## B. PythonAnywhere (free tier works for one gym)
1. Create an account, open a **Bash console**, then run:
   ```bash
   git clone <your repo url> gym && cd gym
   python3.12 -m venv venv && source venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env    # then edit: SECRET_KEY, DEBUG=False, ALLOWED_HOSTS=<you>.pythonanywhere.com, HTTPS=True
   python manage.py migrate && python manage.py collectstatic --noinput
   ```
2. On the **Web** tab, add a new web app with *Manual configuration* and Python 3.12. Set the virtualenv to `/home/<you>/gym/venv`.
3. Edit the WSGI file:
   ```python
   import os, sys
   sys.path.insert(0, "/home/<you>/gym")
   os.environ["DJANGO_SETTINGS_MODULE"] = "gym_core.settings.prod"
   from django.core.wsgi import get_wsgi_application
   application = get_wsgi_application()
   ```
4. Add these static mappings: `/static/` → `/home/<you>/gym/staticfiles` and `/media/` → `/home/<you>/gym/media`.
5. On the **Tasks** tab, add a daily task: `cd ~/gym && venv/bin/python manage.py run_daily`.
6. Reload the web app. HTTPS is automatic on `*.pythonanywhere.com`.

## C. Render.com or a Nepali VPS
- **Render:** `render.yaml` is included. Click *New → Blueprint* and point it at the repo. The blueprint attaches a persistent disk for the SQLite database and media, because Render's normal disk is wiped on every deploy.
- **VPS** (e.g. a Nepali host, DigitalOcean, Hetzner), Ubuntu:
  ```bash
  sudo apt install python3.12-venv nginx certbot python3-certbot-nginx
  # clone, create venv, pip install, .env, migrate, collectstatic as above
  sudo cp docs/gym.service /etc/systemd/system/ && sudo systemctl enable --now gym
  sudo cp docs/nginx.conf /etc/nginx/sites-enabled/gym && sudo systemctl reload nginx
  sudo certbot --nginx -d yourgym.com.np      # free HTTPS
  ```
- **Domain:** point an A record for `yourgym.com.np` (from Mercantile or another `.np` registrar) at the server IP.

## SaaS mode (sell to many gyms)
Set these in `.env`:
```
SAAS_MODE=True
SAAS_BASE_DOMAIN=gymapp.com.np
ALLOWED_HOSTS=.gymapp.com.np
CSRF_TRUSTED_ORIGINS=https://*.gymapp.com.np
```
- **DNS:** add a wildcard record `*.gymapp.com.np` pointing at the server, and get a wildcard HTTPS certificate.
- **Super admin:** log in at `https://gymapp.com.np/` as a superuser of the main database (`python manage.py createsuperuser`) and open **SaaS platform** (`/saas/`).
- **Adding a gym:** click **Add gym**. Each gym gets `https://<name>.gymapp.com.np`, its own database in `tenants_data/` and its own upload folder `media/t/<name>/`. The system generates the owner's username and password and shows them **once**, with Copy and WhatsApp buttons. The owner must choose their own password on first login. The key button on the gym's row gives a forgotten owner a new temporary password. You can also record payments and suspend gyms there.
- **Self-signup:** off by default. Set `SAAS_PUBLIC_SIGNUP=True` to let owners sign up themselves at `/saas/signup/`.
- **Each gym's own look:** owners (and managers) open **Website design** to pick a layout (Classic, Minimal, Split, Showcase), a colour preset or custom colours, a heading font, light or dark mode, and which home-page sections show and in what order. **Gallery** holds photo albums (events, competitions, festivals) that can be public or private and shared by link on Facebook, WhatsApp or Viber.
- **Daily jobs for every gym:** `python manage.py tenants_run run_daily`.
- **After updating the code:** `python manage.py migrate` (main database), then `python manage.py tenants_run migrate` (every gym).
- **Local testing:** `alpha.localhost:8000` works in Chrome and Edge without any DNS setup.
