from django.contrib import admin

from .models import ShippingAddress, StoreSettings, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("username", "email", "role", "email_verified", "is_active", "date_joined")
    list_filter = ("role", "email_verified", "is_active")
    search_fields = ("username", "email", "first_name", "last_name")
    ordering = ("-date_joined",)


@admin.register(StoreSettings)
class StoreSettingsAdmin(admin.ModelAdmin):
    list_display = ("name", "whatsapp_display", "email", "free_shipping_min_qty", "updated_at")


@admin.register(ShippingAddress)
class ShippingAddressAdmin(admin.ModelAdmin):
    list_display = ("user", "label", "nama", "telepon", "is_default", "updated_at")
    list_filter = ("is_default",)
    search_fields = ("user__email", "label", "nama", "telepon", "sekolah", "alamat")
    ordering = ("-updated_at",)
