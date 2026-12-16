from django.urls import path

from . import views

app_name = "trainers"

urlpatterns = [
    path("", views.staff_list, name="list"),
    path("add/", views.staff_form, name="add"),
    path("<int:pk>/", views.staff_detail, name="detail"),
    path("<int:pk>/edit/", views.staff_form, name="edit"),
    path("<int:pk>/salary/", views.salary_add, name="salary"),
    path("<int:pk>/send-to-device/", views.send_to_device, name="send_to_device"),
    path("<int:pk>/check/", views.staff_checkin, name="check"),
    path("payslip/<int:pk>/", views.payslip, name="payslip"),
]
