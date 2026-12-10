from django.urls import path

from . import views

app_name = "notifications"

urlpatterns = [
    path("", views.notification_list, name="list"),
    path("<int:pk>/open/", views.open_notification, name="open"),
    path("read-all/", views.mark_all_read, name="read_all"),
    path("templates/", views.templates, name="templates"),
    path("templates/<int:pk>/", views.template_edit, name="template_edit"),
    path("log/", views.message_log, name="log"),
    path("festivals/", views.festivals, name="festivals"),
    path("due-reminder/<int:member_pk>/", views.send_due_reminder, name="due_reminder"),
]
