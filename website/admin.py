from django.contrib import admin

from .models import Facility, GalleryImage, Inquiry, Testimonial

admin.site.register(Inquiry)
admin.site.register(Testimonial)
admin.site.register(GalleryImage)
admin.site.register(Facility)
