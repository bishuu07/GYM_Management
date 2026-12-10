from django.urls import include, path
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("members", views.MemberViewSet, basename="member")
router.register("plans", views.PlanViewSet, basename="plan")
router.register("payments", views.PaymentViewSet, basename="payment")
router.register("attendance", views.AttendanceViewSet, basename="attendance")
router.register("classes", views.ClassViewSet, basename="class")

urlpatterns = [
    path("auth/token/", obtain_auth_token, name="api_token"),
    path("check-in/", views.check_in, name="api_check_in"),
    path("me/", views.me, name="api_me"),
    path("me/bookings/", views.my_bookings, name="api_my_bookings"),
    path("", include(router.urls)),
]
