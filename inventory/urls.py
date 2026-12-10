from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("equipment/", views.equipment_list, name="equipment"),
    path("equipment/add/", views.equipment_form, name="equipment_add"),
    path("equipment/<int:pk>/edit/", views.equipment_form, name="equipment_edit"),
    path("equipment/<int:pk>/maintenance/", views.maintenance_done, name="maintenance"),
    path("shop/", views.shop, name="shop"),
    path("shop/sell/", views.sell, name="sell"),
    path("shop/product/add/", views.product_form, name="product_add"),
    path("shop/product/<int:pk>/edit/", views.product_form, name="product_edit"),
    path("shop/product/<int:pk>/restock/", views.restock, name="restock"),
    path("shop/sale/<int:pk>/void/", views.void_sale, name="void_sale"),
    path("lockers/", views.lockers, name="lockers"),
    path("lockers/add/", views.locker_form, name="locker_add"),
    path("lockers/bulk/", views.locker_bulk, name="locker_bulk"),
    path("lockers/<int:pk>/edit/", views.locker_form, name="locker_edit"),
    path("lockers/<int:pk>/assign/", views.locker_assign, name="locker_assign"),
    path("lockers/release/<int:pk>/", views.locker_release, name="locker_release"),
]
