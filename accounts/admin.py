from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import ActivityLog, User


@admin.register(User)
class GymUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Gym", {"fields": ("role", "phone", "branch")}),)
    list_display = ("username", "email", "phone", "role", "branch", "is_active")
    list_filter = ("role", "branch", "is_active")


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "user", "action", "model", "object_repr")
    list_filter = ("action", "model")
