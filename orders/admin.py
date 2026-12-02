from django.contrib import admin

from .models import Order, OrderItem


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("name", "color", "size", "qty", "unit_price")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("code", "nama", "telepon", "status", "total", "paid_at", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("code", "nama", "telepon", "sekolah")
    ordering = ("-created_at",)
    inlines = [OrderItemInline]


admin.site.register(OrderItem)
