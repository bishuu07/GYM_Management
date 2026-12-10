from django.urls import path

from . import views

app_name = "classes"

urlpatterns = [
    path("", views.timetable, name="timetable"),
    path("add/", views.class_form, name="add"),
    path("<int:pk>/edit/", views.class_form, name="edit"),
    path("<int:pk>/<str:day>/", views.roster, name="roster"),
    path("my/", views.portal_classes, name="portal"),
]
