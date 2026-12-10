from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import User


class StaffUserForm(UserCreationForm):
    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "phone", "role", "branch"]


class StaffUserEditForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "phone", "role", "branch", "is_active"]
