from django.conf import settings
from django.http import HttpResponseNotFound
from django.shortcuts import render

from .db import use_tenant
from .models import Tenant


def resolve_tenant(host):
    """ktm.gymapp.com -> Tenant(slug="ktm"); custom domains matched exactly. None = main platform."""
    host = host.split(":")[0].lower()
    base = settings.SAAS_BASE_DOMAIN.lower()
    if host in (base, f"www.{base}", "127.0.0.1", "testserver"):
        return None, False
    qs = Tenant.objects.using("registry")
    if host.endswith("." + base):
        return qs.filter(slug=host[: -len(base) - 1]).first(), True
    return qs.filter(domain=host).first(), True


class TenantMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.tenant = None
        if not settings.SAAS_MODE:
            return self.get_response(request)
        tenant, wanted = resolve_tenant(request.get_host())
        if not wanted:
            return self.get_response(request)  # main platform site
        if tenant is None:
            return HttpResponseNotFound("<h1>Gym not found</h1><p>Check the address.</p>")
        if not tenant.is_active or not tenant.is_paid:
            return render(request, "tenants/suspended.html", {"tenant": tenant}, status=402)
        request.tenant = tenant
        with use_tenant(tenant):
            return self.get_response(request)
