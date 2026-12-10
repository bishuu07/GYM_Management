@echo off
REM Start the gym system on this PC / LAN (works offline). Open http://localhost:8000
cd /d "%~dp0"
call venv\Scripts\activate.bat
set DJANGO_SETTINGS_MODULE=gym_core.settings.prod
python manage.py migrate --noinput
python manage.py collectstatic --noinput >nul
start "" http://localhost:8000/dashboard/
waitress-serve --listen=0.0.0.0:8000 gym_core.wsgi:application
