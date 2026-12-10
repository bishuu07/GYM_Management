from django.contrib import admin

from .models import OnlinePayment, Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("invoice_no", "member", "amount", "method", "kind", "date", "is_deleted")
    list_filter = ("method", "kind", "is_deleted")
    search_fields = ("invoice_no", "member__full_name")


admin.site.register(OnlinePayment)
