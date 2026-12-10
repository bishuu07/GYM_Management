from django.contrib import admin

from .models import Booking, GymClass

admin.site.register(GymClass)
admin.site.register(Booking)
