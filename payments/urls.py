from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("", views.payment_list, name="list"),
    path("dues/", views.dues, name="dues"),
    path("closing/", views.daily_closing, name="closing"),
    path("member/<int:member_pk>/add/", views.payment_add, name="add"),
    path("member/<int:member_pk>/refund/", views.refund, name="refund"),
    path("<int:pk>/", views.payment_detail, name="detail"),
    path("<int:pk>/invoice.pdf", views.invoice_pdf, name="invoice"),
    path("<int:pk>/delete/", views.payment_delete, name="delete"),
    path("online/<int:sub_pk>/<str:gateway>/", views.pay_online, name="pay_online"),
    path("online/esewa/return/", views.esewa_return, name="esewa_return"),
    path("online/khalti/return/", views.khalti_return, name="khalti_return"),
    path("online/failed/", views.online_failed, name="online_failed"),
]
