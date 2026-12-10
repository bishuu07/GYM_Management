from django.contrib import admin

from .models import MessageLog, MessageTemplate, Notification

admin.site.register(MessageTemplate)
admin.site.register(Notification)
admin.site.register(MessageLog)
