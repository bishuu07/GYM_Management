from django.urls import path

from . import views

app_name = "workouts"

urlpatterns = [
    path("", views.index, name="index"),
    path("exercise/add/", views.exercise_form, name="exercise_add"),
    path("exercise/<int:pk>/", views.exercise_form, name="exercise_edit"),
    path("food/add/", views.food_form, name="food_add"),
    path("food/<int:pk>/", views.food_form, name="food_edit"),
    path("plan/add/", views.plan_form, name="plan_add"),
    path("plan/<int:pk>/", views.plan_detail, name="plan"),
    path("plan/<int:pk>/edit/", views.plan_form, name="plan_edit"),
    path("plan/<int:pk>/copy/", views.plan_copy, name="plan_copy"),
    path("diet/add/", views.diet_form, name="diet_add"),
    path("diet/<int:pk>/", views.diet_detail, name="diet"),
    path("diet/<int:pk>/edit/", views.diet_form, name="diet_edit"),
    path("member/<int:member_pk>/assign/", views.assign, name="assign"),
    path("member/<int:member_pk>/suggest/", views.suggest, name="suggest"),
    path("member/<int:member_pk>/preview/", views.preview, name="preview"),
]
