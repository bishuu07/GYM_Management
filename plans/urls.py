from django.urls import path

from . import views

app_name = "plans"

urlpatterns = [
    path("", views.plan_list, name="list"),
    path("add/", views.plan_form, name="add"),
    path("<int:pk>/edit/", views.plan_form, name="edit"),
    path("coupons/add/", views.coupon_form, name="coupon_add"),
    path("coupons/<int:pk>/edit/", views.coupon_form, name="coupon_edit"),
    path("renew/<int:member_pk>/", views.renew, name="renew"),
    path("change/<int:member_pk>/", views.change, name="change"),
    path("subscription/<int:pk>/cancel/", views.cancel_subscription, name="cancel"),
    path("quote/", views.quote, name="quote"),
    path("holidays/", views.holidays, name="holidays"),
]
