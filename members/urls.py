from django.urls import path

from . import views

app_name = "members"

urlpatterns = [
    path("", views.member_list, name="list"),
    path("add/", views.member_create, name="add"),
    path("import/", views.import_members, name="import"),
    path("portal/", views.portal, name="portal"),
    path("portal/training/", views.portal_training, name="portal_training"),
    path("<int:pk>/", views.member_detail, name="detail"),
    path("<int:pk>/edit/", views.member_edit, name="edit"),
    path("<int:pk>/delete/", views.member_delete, name="delete"),
    path("<int:pk>/left/", views.member_mark_left, name="left"),
    path("<int:pk>/measurement/", views.add_measurement, name="measurement"),
    path("<int:pk>/freeze/", views.freeze, name="freeze"),
    path("<int:pk>/unfreeze/", views.unfreeze, name="unfreeze"),
    path("<int:pk>/transfer/", views.transfer, name="transfer"),
    path("<int:pk>/send-to-device/", views.send_to_device, name="send_to_device"),
    path("<int:pk>/portal-login/", views.create_portal_login, name="portal_login"),
    path("<int:pk>/qr.png", views.qr_image, name="qr"),
    path("<int:pk>/id-card.pdf", views.id_card, name="id_card"),
]
