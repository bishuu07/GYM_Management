from django.contrib import admin

from .models import BodyMeasurement, Freeze, Member


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = ("member_id", "full_name", "phone", "branch", "status")
    list_filter = ("status", "branch", "gender")
    search_fields = ("member_id", "full_name", "phone")

    def get_queryset(self, request):
        return Member.all_objects.all()


admin.site.register(BodyMeasurement)
admin.site.register(Freeze)
