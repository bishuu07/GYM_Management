import re

from django.conf import settings
from django.core.handlers.wsgi import get_script_name
from django.http import HttpResponseNotFound
from django.shortcuts import redirect, render
from django.urls import reverse, set_script_prefix

from .db import use_tenant
from .models import Tenant

# "_" only so gyms created before slugs were validated (e.g. "test_com") keep working; new slugs can't use it.
PATH_RE = re.compile(r"^/g/(?P<slug>[a-z0-9_-]+)(?P<rest>/.*)?$")

# What the main platform address serves in SaaS mode. Everything else there is gym software, which
# belongs inside a gym (/g/<gym>/ or its subdomain) - the platform database holds no gym data.
PLATFORM_PREFIXES = ("/saas/", "/accounts/", "/static/", "/media/", "/i18n/", "/django-admin/",
                     "/manifest.webmanifest", "/sw.js", "/pwa-icon-", "/offline/", "/robots.txt")


def resolve_tenant(host):
    """ktm.gymapp.com -> Tenant(slug="ktm"); custom domains matched exactly. None = main platform."""
    host = host.split(":")[0].lower()
    base = settings.SAAS_BASE_DOMAIN.lower()
    if host in (base, f"www.{base}", "127.0.0.1", "localhost", "testserver") or settings.SAAS_ROUTING == "path":
        return None, False
    qs = Tenant.objects.using("registry")
    if host.endswith("." + base):
        return qs.filter(slug=host[: -len(base) - 1]).first(), True
    return qs.filter(domain=host).first(), True


def _enter_path_prefix(request, prefix, rest):
    """Serve /g/<gym>/members/ as /members/ with a script prefix, so every reverse()/{% url %}
    automatically produces /g/<gym>/... links and the rest of the code needs no changes."""
    request.path_info = rest or "/"
    request.META["SCRIPT_NAME"] = prefix
    request.META["PATH_INFO"] = request.path_info
    set_script_prefix(prefix + "/")


def _session_cookie(tenant):
    return f"{settings.SESSION_COOKIE_NAME}_{tenant.slug}"


class TenantMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # The script prefix is per-thread state: set it from this request and put it back afterwards, so a
        # /g/<gym>/ prefix can never leak into the next request served by the same worker.
        base = get_script_name(request.META)
        set_script_prefix(base.rstrip("/") + "/")
        try:
            return self._handle(request)
        finally:
            set_script_prefix(base.rstrip("/") + "/")

    def _handle(self, request):
        request.tenant = None
        request.platform = False
        if not settings.SAAS_MODE:
            return self.get_response(request)

        tenant, wanted = resolve_tenant(request.get_host())
        path_based = False
        if not wanted:
            m = PATH_RE.match(request.path_info)
            if m is None:
                return self._platform(request)
            if m.group("rest") is None:  # /g/powerhouse -> /g/powerhouse/
                return redirect(request.path_info + "/")
            tenant = Tenant.objects.using("registry").filter(slug=m.group("slug")).first()
            wanted = path_based = True
            if tenant is not None:
                _enter_path_prefix(request, tenant.path_prefix, m.group("rest"))

        if tenant is None:
            return HttpResponseNotFound("<h1>Gym not found</h1><p>Check the address.</p>")
        if tenant.is_pending:
            return render(request, "tenants/pending.html", {"tenant": tenant}, status=403)
        if not tenant.is_active or not tenant.is_paid:
            return render(request, "tenants/suspended.html", {"tenant": tenant}, status=402)
        request.tenant = tenant
        if path_based:
            # All gyms share one host, so give each its own login cookie: logging in to one gym must not
            # log you out of the platform or of another gym.
            return self._with_own_session_cookie(request, tenant)
        with use_tenant(tenant):
            return self.get_response(request)

    def _with_own_session_cookie(self, request, tenant):
        name, own = settings.SESSION_COOKIE_NAME, _session_cookie(tenant)
        request.COOKIES.pop(name, None)
        if own in request.COOKIES:
            request.COOKIES[name] = request.COOKIES[own]
        with use_tenant(tenant):
            response = self.get_response(request)
        if name in response.cookies:
            morsel = response.cookies.pop(name)
            response.set_cookie(own, morsel.value, max_age=morsel["max-age"] or None,
                                path=f"{tenant.path_prefix}/", secure=bool(morsel["secure"]),
                                httponly=bool(morsel["httponly"]), samesite=morsel["samesite"] or None)
            if not morsel.value:  # logout / flushed session
                response.delete_cookie(own, path=f"{tenant.path_prefix}/", samesite=morsel["samesite"] or None)
        return response

    def _platform(self, request):
        """Main address: super admin console, gym sign-up and login only."""
        request.platform = True
        path = request.path_info
        if path == "/":
            user_wants = reverse("tenants:signup") if settings.SAAS_PUBLIC_SIGNUP else reverse("accounts:login")
            return redirect(reverse("tenants:dashboard") if request.COOKIES.get(settings.SESSION_COOKIE_NAME)
                            else user_wants)
        if not path.startswith(PLATFORM_PREFIXES):
            return redirect("tenants:dashboard")
        return self.get_response(request)
