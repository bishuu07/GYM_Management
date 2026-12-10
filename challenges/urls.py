from django.urls import path

from . import views

app_name = "challenges"

urlpatterns = [
    path("", views.board, name="board"),
    path("add/", views.challenge_form, name="add"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/edit/", views.challenge_form, name="edit"),
    path("my/", views.portal, name="portal"),
]
