from .models import GymSettings


def gym(request):
    from django.conf import settings

    ctx = {"gym": GymSettings.load(), "saas_mode": settings.SAAS_MODE}
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        from branches.models import Branch
        from notifications.models import Notification

        ctx["all_branches"] = Branch.objects.filter(is_active=True)
        ctx["current_branch"] = getattr(request, "branch", None)
        ctx["unread_notifications"] = Notification.objects.filter(is_read=False).order_by("-created_at")[:8]
        ctx["unread_count"] = Notification.objects.filter(is_read=False).count()
    return ctx
