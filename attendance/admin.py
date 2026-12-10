from django.contrib import admin

from .models import Attendance


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("member", "date", "check_in", "check_out", "method")
    list_filter = ("date", "method")
