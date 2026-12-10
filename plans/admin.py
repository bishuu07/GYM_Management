from django.contrib import admin

from .models import Coupon, Plan, Subscription

admin.site.register(Plan)
admin.site.register(Coupon)


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("member", "plan", "start_date", "end_date", "final_amount", "status")
    list_filter = ("status", "plan")
