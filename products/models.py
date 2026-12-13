"""Catalog models: Category, Product, and ProductImage.

Images are stored as files under MEDIA_ROOT (see settings.MEDIA_URL/MEDIA_ROOT)
and referenced from the database — the DB is the source of truth for *which*
images exist and *where* they belong; the files live on disk. This is the
standard Django ImageField pattern (option A1 from the plan).
"""
from django.db import models


class Category(models.Model):
    """A product category (SD, SMP, SMA, Pramuka, Atribut, ...).

    ``slug`` is the stable public identifier used by the frontend (``Category.id``).
    """

    slug = models.SlugField(max_length=32, primary_key=True)
    name = models.CharField(max_length=120)
    label = models.CharField(max_length=60, blank=True, default="")
    blurb = models.TextField(blank=True, default="")
    # Garment type used for the SVG fallback art when a category has no photo.
    art = models.CharField(max_length=32, blank=True, default="kemeja")
    color = models.CharField(max_length=9, blank=True, default="#000000")
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "slug"]
        verbose_name = "Kategori"
        verbose_name_plural = "Kategori"

    def __str__(self) -> str:
        return self.name


class Product(models.Model):
    """A uniform product. Prices/names are authoritative here (used by orders)."""

    class Gender(models.TextChoices):
        PUTRA = "putra", "Putra"
        PUTRI = "putri", "Putri"
        UNISEX = "unisex", "Unisex"

    class GarmentType(models.TextChoices):
        KEMEJA = "kemeja", "Kemeja"
        BLUS = "blus", "Blus"
        KAOS = "kaos", "Kaos"
        BATIK = "batik", "Batik"
        JAKET = "jaket", "Jaket"
        CELANA = "celana", "Celana"
        ROK = "rok", "Rok"
        SETELAN = "setelan", "Setelan"
        KERUDUNG = "kerudung", "Kerudung"
        DASI = "dasi", "Dasi"
        TOPI = "topi", "Topi"
        SABUK = "sabuk", "Sabuk"

    slug = models.SlugField(max_length=160, unique=True)
    name = models.CharField(max_length=200)
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="products"
    )
    type = models.CharField(max_length=32, choices=GarmentType.choices)
    gender = models.CharField(max_length=16, choices=Gender.choices, default=Gender.UNISEX)
    price = models.PositiveIntegerField(default=0)  # rupiah
    compare_at = models.PositiveIntegerField(null=True, blank=True)  # rupiah, strikethrough price
    badge = models.CharField(max_length=40, blank=True, default="")
    material = models.CharField(max_length=120, blank=True, default="")
    details = models.JSONField(default=list, blank=True)  # list[str]
    sort_order = models.PositiveIntegerField(default=0)
    accent = models.CharField(max_length=9, blank=True, default="")
    sizes = models.JSONField(default=list, blank=True)  # list[str]
    sold_out = models.JSONField(default=list, blank=True)  # list[str] of sizes
    colors = models.JSONField(default=list, blank=True)  # list[{name, hex}]
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "slug"]
        verbose_name = "Produk"
        verbose_name_plural = "Produk"

    def __str__(self) -> str:
        return self.name


def product_image_upload_to(instance: "ProductImage", filename: str) -> str:
    """Store images under media/products/<slug>/<filename>."""
    import os

    slug = instance.product.slug if instance.product_id else "misc"
    safe = os.path.basename(filename).replace(" ", "-")
    return f"products/{slug}/{safe}"


class ProductImage(models.Model):
    """A photo belonging to a product, optionally tied to a specific color.

    ``color_name`` matches ``ColorOption.name`` in the frontend so the gallery
    can show the right photo per selected color. ``order`` controls sequence.
    """

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="images"
    )
    color_name = models.CharField(max_length=80, blank=True, default="")
    image = models.ImageField(upload_to=product_image_upload_to)
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "Gambar Produk"
        verbose_name_plural = "Gambar Produk"

    def __str__(self) -> str:
        return f"{self.product.slug} / {self.color_name or '-'} #{self.order}"