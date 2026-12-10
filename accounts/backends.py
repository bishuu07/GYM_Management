from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q


class UsernameEmailPhoneBackend(ModelBackend):
    """Login with username, email or phone number."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None
        User = get_user_model()
        users = User.objects.filter(Q(username__iexact=username) | Q(email__iexact=username) | Q(phone=username))
        for user in users:
            if user.check_password(password) and self.user_can_authenticate(user):
                return user
        User().set_password(password)  # equalise timing
        return None
