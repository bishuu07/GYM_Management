from django.shortcuts import redirect

from .models import GymSettings

ALLOWED_PREFIXES = ("/setup/", "/static/", "/media/", "/django-admin/", "/i18n/", "/saas/", "/api/",
                    "/manifest.webmanifest", "/sw.js", "/pwa-icon-", "/offline/")


class SetupWizardMiddleware:
    """Send everyone to the setup wizard until the first gym is configured."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # The SaaS platform address has no gym of its own, so it never needs the wizard.
        if not getattr(request, "platform", False) and not request.path_info.startswith(ALLOWED_PREFIXES):
            if not GymSettings.load().setup_complete:
                return redirect("gymsettings:wizard")
        return self.get_response(request)
