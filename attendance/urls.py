from django.urls import path

from . import views

app_name = "attendance"

urlpatterns = [
    path("", views.attendance_list, name="list"),
    path("kiosk/", views.kiosk, name="kiosk"),
    path("search/", views.search, name="search"),
    path("check-in/", views.check_in, name="check_in"),
    path("checkout-all/", views.checkout_all, name="checkout_all"),
    path("live/", views.live_count, name="live"),
    path("enroll/<str:kind>/<int:pk>/", views.enroll_start, name="enroll"),
    path("enroll/status/<int:pk>/", views.enroll_status, name="enroll_status"),
]
