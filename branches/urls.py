from django.urls import path

from . import views

app_name = "branches"

urlpatterns = [
    path("", views.branch_list, name="list"),
    path("add/", views.branch_form, name="add"),
    path("<int:pk>/edit/", views.branch_form, name="edit"),
    path("switch/", views.switch, name="switch"),
]
