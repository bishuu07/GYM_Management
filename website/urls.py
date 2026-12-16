from django.urls import path

from . import views

app_name = "website"

urlpatterns = [
    path("", views.home, name="home"),
    path("robots.txt", views.robots),
    path("sitemap.xml", views.sitemap),
    path("gallery/", views.gallery, name="gallery"),
    path("gallery/<str:slug>/", views.album, name="album"),
    path("website/design/", views.design, name="design"),
    path("website/gallery/", views.gallery_manage, name="gallery_manage"),
    path("website/gallery/<int:pk>/", views.album_manage, name="album_manage"),
    path("website/gallery/<int:pk>/delete/", views.album_delete, name="album_delete"),
    path("website/photo/<int:pk>/", views.photo_action, name="photo_action"),
    path("inquiries/", views.inquiries, name="inquiries"),
    path("inquiries/<int:pk>/", views.inquiry_edit, name="inquiry_edit"),
    path("inquiries/<int:pk>/convert/", views.inquiry_convert, name="inquiry_convert"),
]
