import secrets
from datetime import date

from django.conf import settings
from django.db import models


# Same alphabet as the frontend (src/lib/order.ts): excludes I, L, O, 0 and 1 to avoid confusion.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def generate_order_code() -> str:
    d = date.today()
    suffix = "".join(secrets.choice(CODE_ALPHABET) for _ in range(4))
    return f"SBH-{d.strftime('%m%d')}-{suffix}"


def _unique_code() -> str:
    base = generate_order_code()
    candidate = base
    for _ in range(50):
        if not Order.objects.filter(code=candidate).exists():
            return candidate
        tail = "".join(secrets.choice(CODE_ALPHABET) for _ in range(2))
        candidate = f"{base}-{tail}"
    import time

    # Practically unreachable; final fallback guarantees uniqueness.
    return f"{base}-{int(time.time())}"


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Menunggu konfirmasi"
        CONFIRMED = "CONFIRMED", "Dikonfirmasi"
        PAID = "PAID", "Lunas / Dibayar"
        REJECTED = "REJECTED", "Ditolak"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="orders"
    )
    code = models.CharField(max_length=24, unique=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)

    nama = models.CharField(max_length=120)
    telepon = models.CharField(max_length=32)
    sekolah = models.CharField(max_length=160, blank=True, default="")
    alamat = models.TextField()
    catatan = models.TextField(blank=True, default="")

    subtotal = models.PositiveIntegerField(default=0)          # rupiah
    ongkir = models.PositiveIntegerField(null=True, blank=True)  # set oleh admin saat konfirmasi
    total = models.PositiveIntegerField(default=0)            # subtotal + ongkir

    paid_at = models.DateTimeField(null=True, blank=True)
    note_admin = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = _unique_code()
        super().save(*args, **kwargs)


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product_slug = models.CharField(max_length=160)
    name = models.CharField(max_length=200)
    color = models.CharField(max_length=80)
    size = models.CharField(max_length=32)
    qty = models.PositiveIntegerField(default=1)
    unit_price = models.PositiveIntegerField(default=0)  # rupiah

    class Meta:
        ordering = ["id"]

    @property
    def line_total(self) -> int:
        return self.unit_price * self.qty
