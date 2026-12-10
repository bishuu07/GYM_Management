from django.urls import path

from . import views

app_name = "gymsettings"

urlpatterns = [
    path("", views.wizard, name="wizard"),
    path("settings/", views.settings_view, name="settings"),
    path("backup/", views.backup_page, name="backup"),
    path("backup/download/", views.backup_download, name="backup_download"),
    path("backup/restore/", views.backup_restore, name="backup_restore"),
    path("devices/", views.devices, name="devices"),
    path("bs-calendar/", views.bs_calendar, name="bs_calendar"),
]
