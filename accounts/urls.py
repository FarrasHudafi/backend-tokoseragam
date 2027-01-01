from django.urls import path

from . import views

urlpatterns = [
    path("csrf", views.csrf_token_view),
    path("config", views.auth_config),
    path("register", views.register),
    path("verify-email", views.verify_email_view),
    path("resend-verification", views.resend_verification_view),
    path("login", views.login_view),
    path("google", views.google_login_view),
    path("logout", views.logout_view),
    path("me", views.me),
    path("change-password", views.change_password),
    path("addresses/", views.addresses_collection),
    path("addresses/<int:address_id>/", views.address_detail),
    path("store-settings", views.store_settings_public),
    path("admin/customers/", views.admin_customers_list),
    path("admin/customers/<int:user_id>/", views.admin_customer_update),
    path("admin/store-settings/", views.admin_store_settings),
]
