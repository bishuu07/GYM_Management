from django.urls import path

from . import views

app_name = "tenants"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("add/", views.add_gym, name="add"),
    path("signup/", views.signup, name="signup"),
]
