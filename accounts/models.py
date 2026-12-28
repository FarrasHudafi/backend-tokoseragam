from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Shop user. Customers register themselves; admins are seeded from SQL."""

    class Role(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        ADMIN = "admin", "Admin"

    role = models.CharField(max_length=16, choices=Role.choices, default=Role.CUSTOMER)

    def is_admin(self) -> bool:
        return self.role == self.Role.ADMIN or bool(self.is_superuser)


class StoreSettings(models.Model):
    """Singleton store profile & operational settings managed from /admin/pengaturan."""

    name = models.CharField(max_length=120, default="Seragam Buah Hati")
    tagline = models.CharField(max_length=160, default="Toko seragam sekolah")
    whatsapp = models.CharField(max_length=32, default="6282258690288")
    whatsapp_display = models.CharField(max_length=32, default="082258690288")
    email = models.EmailField(max_length=160, default="info@seragambuahhati.id")
    address = models.TextField(default="Jl. Raya Boulevard No. 45, Jakarta Timur")
    hours = models.CharField(max_length=160, default="Senin sampai Sabtu, 08.00 - 17.00 WIB")
    free_shipping_min_qty = models.PositiveIntegerField(default=20)
    bank_info = models.TextField(blank=True, default="")
    instagram = models.CharField(max_length=240, blank=True, default="")
    facebook = models.CharField(max_length=240, blank=True, default="")
    tiktok = models.CharField(max_length=240, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Store Settings"
        verbose_name_plural = "Store Settings"

    @classmethod
    def get_solo(cls) -> "StoreSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self) -> str:
        return self.name
