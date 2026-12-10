from django.urls import path

from . import views

app_name = "website"

urlpatterns = [
    path("", views.home, name="home"),
    path("robots.txt", views.robots),
    path("sitemap.xml", views.sitemap),
    path("inquiries/", views.inquiries, name="inquiries"),
    path("inquiries/<int:pk>/", views.inquiry_edit, name="inquiry_edit"),
    path("inquiries/<int:pk>/convert/", views.inquiry_convert, name="inquiry_convert"),
]
