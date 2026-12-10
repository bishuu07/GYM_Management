@echo off
REM Schedule this in Windows Task Scheduler (daily, e.g. 6:00 AM):
REM reminders (expiry / birthday / absent), status refresh and DB backup.
cd /d "%~dp0"
call venv\Scripts\activate.bat
python manage.py run_daily >> backups\daily.log 2>&1
