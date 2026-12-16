from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .forms import StaffUserEditForm, StaffUserForm
from .models import ActivityLog, LoginAttempt, User
from .utils import log_activity, role_required


def _client_ip(request):
    return request.META.get("REMOTE_ADDR")


class LoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def _recent_failures(self, identifier):
        since = timezone.now() - timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
        return LoginAttempt.objects.filter(identifier=identifier.lower(), timestamp__gte=since).count()

    def post(self, request, *args, **kwargs):
        identifier = (request.POST.get("username") or "").strip()
        if identifier and self._recent_failures(identifier) >= settings.LOGIN_MAX_ATTEMPTS:
            messages.error(request, f"Too many failed attempts. Try again in {settings.LOGIN_LOCKOUT_MINUTES} minutes.")
            return self.render_to_response(self.get_context_data(form=self.get_form(), locked=True))
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        identifier = (self.request.POST.get("username") or "").strip().lower()
        if identifier:
            LoginAttempt.objects.create(identifier=identifier, ip=_client_ip(self.request))
        return self.render_to_response(self.get_context_data(form=form, shake=True))

    def form_valid(self, form):
        LoginAttempt.objects.filter(identifier=form.get_user().username.lower()).delete()
        response = super().form_valid(form)
        log_activity(self.request.user, "login", self.request.user)
        return response

    def get_success_url(self):
        if self.request.user.is_member:
            return reverse("members:portal")
        return super().get_success_url()


@role_required()
def user_list(request):
    users = User.objects.exclude(role=User.MEMBER).select_related("branch").order_by("username")
    return render(request, "accounts/user_list.html", {"users": users})


@role_required()
def user_create(request):
    form = StaffUserForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        log_activity(request.user, "created", user)
        messages.success(request, f"User {user.username} created.")
        return redirect("accounts:user_list")
    return render(request, "accounts/form.html", {"form": form, "title": "Add staff user"})


@role_required()
def user_edit(request, pk):
    obj = get_object_or_404(User, pk=pk)
    form = StaffUserEditForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        log_activity(request.user, "updated", obj)
        messages.success(request, "User updated.")
        return redirect("accounts:user_list")
    return render(request, "accounts/form.html", {"form": form, "title": f"Edit {obj.username}"})


@role_required("manager")
def activity_log(request):
    logs = ActivityLog.objects.select_related("user")
    page = Paginator(logs, 50).get_page(request.GET.get("page"))
    return render(request, "accounts/activity_log.html", {"page": page})


class PasswordChangeView(auth_views.PasswordChangeView):
    """Normal "change password", and the forced first-login change after the platform admin set a password."""
    template_name = "accounts/form.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["title"] = "Choose your password" if self.request.user.must_change_password else "Change password"
        if self.request.user.must_change_password:
            ctx["help"] = ("You are logged in with a temporary password from the platform admin. "
                           "Choose your own password (at least 8 characters) to continue.")
        return ctx

    def form_valid(self, form):
        first_time = self.request.user.must_change_password
        response = super().form_valid(form)  # keeps the user logged in
        user = form.user
        if user.must_change_password:
            user.must_change_password = False
            user.save(update_fields=["must_change_password"])
        log_activity(user, "updated", user, "Password changed")
        if first_time:
            messages.success(self.request, "Password saved. Now make your gym's website your own.")
            return redirect("website:design" if user.has_role("manager") else "reports:dashboard")
        messages.success(self.request, "Password changed.")
        return response

    def get_success_url(self):
        return reverse("reports:dashboard")
