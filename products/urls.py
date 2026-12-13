from django.urls import path

from . import views

urlpatterns = [
    # Public catalog
    path("categories/", views.category_list, name="category_list"),
    path("products/", views.product_list, name="product_list"),
    path("products/images/<int:image_id>/", views.product_image, name="product_image"),
    path("products/<slug:slug>/", views.product_detail, name="product_detail"),
    # Admin catalog management
    path("admin/products/", views.admin_product_list, name="admin_product_list"),
    path("admin/products/create/", views.admin_product_create, name="admin_product_create"),
    path("admin/products/<int:product_id>/", views.admin_product_update, name="admin_product_update"),
    path("admin/products/<int:product_id>/delete/", views.admin_product_delete, name="admin_product_delete"),
    path("admin/products/<int:product_id>/images/", views.admin_image_upload, name="admin_image_upload"),
    path("admin/images/<int:image_id>/", views.admin_image_update, name="admin_image_update"),
    path("admin/images/<int:image_id>/delete/", views.admin_image_delete, name="admin_image_delete"),
]