from django.contrib import admin

from .models import Equipment, Locker, LockerAssignment, MaintenanceLog, Product, Sale, StockEntry

for m in (Equipment, MaintenanceLog, Product, StockEntry, Sale, Locker, LockerAssignment):
    admin.site.register(m)
