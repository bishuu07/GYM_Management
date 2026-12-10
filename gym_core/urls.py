from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from gymsettings import pwa

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),
    path("accounts/", include("accounts.urls")),
    path("setup/", include("gymsettings.urls")),
    path("branches/", include("branches.urls")),
    path("members/", include("members.urls")),
    path("plans/", include("plans.urls")),
    path("payments/", include("payments.urls")),
    path("attendance/", include("attendance.urls")),
    path("staff/", include("trainers.urls")),
    path("expenses/", include("expenses.urls")),
    path("notifications/", include("notifications.urls")),
    path("dashboard/", include("reports.urls")),
    path("workouts/", include("workouts.urls")),
    path("classes/", include("classes.urls")),
    path("inventory/", include("inventory.urls")),
    path("challenges/", include("challenges.urls")),
    path("api/v1/", include("api.urls")),
    path("saas/", include("tenants.urls")),
    path("manifest.webmanifest", pwa.manifest, name="manifest"),
    path("sw.js", pwa.service_worker, name="sw"),
    path("offline/", pwa.offline, name="offline"),
    path("pwa-icon-<int:size>.png", pwa.icon, name="pwa_icon"),
    path("", include("website.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
else:
    # Serve media on an offline LAN install too (small gyms, no nginx).
    from django.urls import re_path
    from django.views.static import serve

    urlpatterns += [re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT})]
