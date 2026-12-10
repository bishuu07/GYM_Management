from django.contrib import admin

from .models import Tenant, TenantInvoice

admin.site.register(Tenant)
admin.site.register(TenantInvoice)
