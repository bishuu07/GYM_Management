from django.contrib import admin

from .models import SalaryPayment, Staff, StaffAttendance

admin.site.register(Staff)
admin.site.register(SalaryPayment)
admin.site.register(StaffAttendance)
