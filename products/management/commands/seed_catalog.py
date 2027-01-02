"""Seed the product catalog from the static fixture and copy image files.

Usage:
    python manage.py seed_catalog            # idempotent: upsert categories/products,
                                            # add seed images only to products that
                                            # currently have none.
    python manage.py seed_catalog --reset   # wipe products/categories first.
    python manage.py seed_catalog --assets-dir <path>   # override seed asset dir.

Image files are copied from ``backend/seed-assets`` into MEDIA_ROOT so the
database (not the frontend directory) becomes the source of truth. The seed
assets live inside the backend so it is self-contained and deployable.
"""
import os
import shutil
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand

from products import seed_data
from products.models import Category, Product, ProductImage


class Command(BaseCommand):
    help = "Seed kategori, produk, dan gambar dari fixture katalog statis."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Hapus semua produk & kategori sebelum seed.",
        )
        parser.add_argument(
            "--assets-dir",
            type=str,
            default="",
            help="Folder aset seed (default: backend/seed-assets).",
        )
        parser.add_argument(
            "--refresh-images",
            nargs="*",
            default=None,
            help="Ganti ulang gambar dari seed-assets untuk slug tertentu (atau semua jika kosong).",
        )

    def handle(self, *args, **options):
        base_dir = Path(settings.BASE_DIR)
        asset_dir = (
            Path(options["assets_dir"])
            if options["assets_dir"]
            else base_dir / "seed-assets"
        )
        if not asset_dir.exists():
            self.stderr.write(self.style.WARNING(f"Folder aset seed tidak ditemukan: {asset_dir}"))

        if options["reset"]:
            self.stdout.write("Menghapus data katalog lama...")
            ProductImage.objects.all().delete()
            Product.objects.all().delete()
            Category.objects.all().delete()

        # --- Categories -------------------------------------------------
        cat_count = 0
        for c in seed_data.CATEGORIES:
            Category.objects.update_or_create(
                slug=c["slug"],
                defaults={
                    "name": c["name"],
                    "label": c["label"],
                    "blurb": c["blurb"],
                    "art": c["art"],
                    "color": c["color"],
                    "sort_order": c["sort_order"],
                },
            )
            cat_count += 1
        self.stdout.write(self.style.SUCCESS(f"Kategori: {cat_count}"))

        refresh_opt = options["refresh_images"]
        refresh_all = refresh_opt is not None and len(refresh_opt) == 0
        refresh_slugs = set(refresh_opt or [])

        # --- Products ---------------------------------------------------
        prod_count = 0
        img_created = 0
        missing_files = []
        for p in seed_data.PRODUCTS:
            category = Category.objects.filter(slug=p["category_id"]).first()
            if not category:
                self.stderr.write(self.style.WARNING(f"Kategori '{p['category_id']}' tidak ada, lewati {p['slug']}"))
                continue
            product, created = Product.objects.update_or_create(
                slug=p["slug"],
                defaults={
                    "name": p["name"],
                    "category": category,
                    "type": p["type"],
                    "gender": p["gender"],
                    "price": p["price"],
                    "compare_at": p["compare_at"],
                    "badge": p["badge"],
                    "material": p["material"],
                    "details": p["details"],
                    "sort_order": p["sort_order"],
                    "accent": p["accent"],
                    "sizes": p["sizes"],
                    "sold_out": p["sold_out"],
                    "colors": p["colors"],
                },
            )
            prod_count += 1

            should_refresh = refresh_all or (product.slug in refresh_slugs)
            # Add seed images only when the product has none yet (idempotent,
            # preserves any images an admin uploaded later) unless --refresh-images is passed.
            if product.images.exists() and not should_refresh:
                continue

            old_images = list(product.images.all()) if should_refresh else []

            order = 0
            created_for_product = 0
            for color_name, public_path in p.get("images", []):
                src = asset_dir / public_path.lstrip("/")
                if not src.exists():
                    missing_files.append(f"{product.slug}: {public_path}")
                    continue
                basename = os.path.basename(src.name)
                try:
                    with open(src, "rb") as f:
                        img = ProductImage(product=product, color_name=color_name, order=order)
                        img.image.save(basename, File(f), save=False)
                        img.save()
                    img_created += 1
                    created_for_product += 1
                    order += 1
                except Exception as exc:  # noqa: BLE001
                    self.stderr.write(self.style.WARNING(f"Gagal menyalin {public_path}: {exc}"))

            if should_refresh and created_for_product > 0:
                for old in old_images:
                    try:
                        if old.image:
                            old.image.storage.delete(old.image.name)
                    except Exception:
                        pass
                    old.delete()

        self.stdout.write(self.style.SUCCESS(f"Produk: {prod_count}"))
        self.stdout.write(self.style.SUCCESS(f"Gambar dibuat: {img_created}"))
        if missing_files:
            self.stdout.write(self.style.WARNING(f"Berkas gambar tidak ditemukan ({len(missing_files)}):"))
            for m in missing_files:
                self.stdout.write(self.style.WARNING(f"  - {m}"))
        self.stdout.write(self.style.SUCCESS("Seed katalog selesai."))