from django.contrib import admin

from .models import Challenge, ChallengeEntry

admin.site.register(Challenge)
admin.site.register(ChallengeEntry)
