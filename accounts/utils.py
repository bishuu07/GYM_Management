from functools import wraps

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect

from .models import ActivityLog

STAFF = ("manager", "receptionist", "trainer", "accountant")
FRONT_DESK = ("manager", "receptionist")
MONEY = ("manager", "receptionist", "accountant")


def log_activity(user, action, obj=None, detail=""):
    ActivityLog.objects.create(
        user=user if getattr(user, "is_authenticated", False) else None,
        action=action,
        model=obj.__class__.__name__ if obj is not None else "",
        object_repr=str(obj)[:200] if obj is not None else "",
        detail=detail[:1000],
    )


def role_required(*roles):
    """Decorator: owner always allowed; members are sent to their portal."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            user = request.user
            if not user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if user.is_member:
                return redirect("members:portal")
            # role_required() with no roles = owner only
            if not user.has_role(*roles):
                messages.error(request, "You don't have permission for that page.")
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


staff_required = role_required(*STAFF)


class RoleRequiredMixin(LoginRequiredMixin):
    roles = STAFF

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if request.user.is_member:
            return redirect("members:portal")
        if not request.user.has_role(*self.roles):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)
