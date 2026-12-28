"""API views for the product catalog.

Public endpoints power the storefront; ``admin_*`` endpoints power the
/admin/produk dashboard (guarded by the same ``is_admin()`` check used by
orders). Images are served through ``product_image`` so they flow via the
existing same-origin Next.js proxy.
"""
import json
import mimetypes

# Python 3.11's mimetypes database does not know .webp yet; register it so
# product images are served with the correct Content-Type.
mimetypes.add_type("image/webp", ".webp")

from django.db.models import Max, Q
from django.http import FileResponse, HttpRequest, HttpResponseRedirect, JsonResponse
from django.utils.text import slugify
from PIL import Image as PILImage, UnidentifiedImageError

from .models import Category, Product, ProductImage
from .serializers import category_payload, image_url, product_payload

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


# --------------------------------------------------------------------- helpers


def _json_body(request: HttpRequest) -> dict:
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


def _is_admin(request: HttpRequest) -> bool:
    return request.user.is_authenticated and request.user.is_admin()


def _as_int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _str_list(value) -> list:
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


def _color_list(value) -> list:
    """Normalize a colors payload to [{name, hex}, ...]."""
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
            hexv = str(item.get("hex") or "").strip()
            if name:
                out.append({"name": name[:80], "hex": hexv[:9] or "#000000"})
    return out


def _delete_image_file(img: ProductImage) -> None:
    """Remove the backing file from storage (best-effort)."""
    try:
        if img.image:
            img.image.storage.delete(img.image.name)
    except Exception:
        pass


def _validate_upload(file_obj) -> str | None:
    """Return an error message, or None when the upload is acceptable."""
    if getattr(file_obj, "size", 0) > MAX_IMAGE_BYTES:
        return "Ukuran gambar maksimal 5 MB."
    content_type = (getattr(file_obj, "content_type", "") or "").lower()
    if content_type and not content_type.startswith("image/"):
        return "File harus berupa gambar."
    try:
        file_obj.seek(0)
        with PILImage.open(file_obj) as im:
            im.verify()
        file_obj.seek(0)
    except (UnidentifiedImageError, OSError, ValueError):
        return "File bukan gambar yang valid."
    return None


# Product field parsing shared by create & update.
_PRODUCT_FIELDS = {
    "slug": "slug",
    "name": "name",
    "categoryId": "category_id",
    "type": "type",
    "gender": "gender",
    "price": "price",
    "compareAt": "compare_at",
    "badge": "badge",
    "material": "material",
    "details": "details",
    "order": "sort_order",
    "accent": "accent",
    "sizes": "sizes",
    "soldOut": "sold_out",
    "colors": "colors",
}


def _parse_product(data: dict, *, existing: Product | None = None) -> tuple[dict, str | None]:
    """Build model kwargs from a request body. Returns (kwargs, error)."""
    kwargs: dict = {}
    is_create = existing is None

    def has(key: str) -> bool:
        return key in data

    # slug
    if has("slug") or is_create:
        raw = str(data.get("slug") or "").strip()
        slug = slugify(raw)[:160] if raw else ""
        if is_create and not slug:
            # fall back to a slug derived from the name
            slug = slugify(str(data.get("name") or ""))[:160]
        if slug:
            qs = Product.objects.filter(slug=slug)
            if existing is not None:
                qs = qs.exclude(pk=existing.pk)
            if qs.exists():
                return {}, f"Slug '{slug}' sudah dipakai produk lain."
            kwargs["slug"] = slug
        elif is_create:
            return {}, "Slug produk wajib diisi."

    # name
    if has("name") or is_create:
        name = str(data.get("name") or "").strip()
        if not name:
            return {}, "Nama produk wajib diisi."
        kwargs["name"] = name[:200]

    # category
    if has("categoryId") or is_create:
        cat_id = str(data.get("categoryId") or "").strip()
        if not cat_id:
            return {}, "Kategori wajib dipilih."
        if not Category.objects.filter(slug=cat_id).exists():
            return {}, f"Kategori '{cat_id}' tidak ditemukan."
        kwargs["category_id"] = cat_id

    # type
    if has("type") or is_create:
        t = str(data.get("type") or "").strip()
        valid = [c[0] for c in Product.GarmentType.choices]
        if t not in valid:
            return {}, f"Tipe produk tidak valid. Pilihan: {valid}"
        kwargs["type"] = t

    # gender
    if has("gender"):
        g = str(data.get("gender") or "").strip() or Product.Gender.UNISEX
        if g not in [c[0] for c in Product.Gender.choices]:
            return {}, "Gender tidak valid."
        kwargs["gender"] = g
    elif is_create:
        kwargs["gender"] = Product.Gender.UNISEX

    # price
    if has("price") or is_create:
        price = _as_int(data.get("price"), -1)
        if price is None or price < 0:
            return {}, "Harga harus berupa angka positif."
        kwargs["price"] = price

    # compare_at
    if has("compareAt"):
        raw = data.get("compareAt")
        if raw in (None, ""):
            kwargs["compare_at"] = None
        else:
            ca = _as_int(raw, -1)
            if ca is None or ca < 0:
                return {}, "Harga coret tidak valid."
            kwargs["compare_at"] = ca

    # simple strings
    if has("badge"):
        kwargs["badge"] = str(data.get("badge") or "").strip()[:40]
    if has("material"):
        kwargs["material"] = str(data.get("material") or "").strip()[:120]
    if has("accent"):
        kwargs["accent"] = str(data.get("accent") or "").strip()[:9]

    # list fields
    if has("details"):
        kwargs["details"] = _str_list(data.get("details"))
    if has("sizes"):
        kwargs["sizes"] = _str_list(data.get("sizes"))
    if has("soldOut"):
        kwargs["sold_out"] = _str_list(data.get("soldOut"))
    if has("colors"):
        kwargs["colors"] = _color_list(data.get("colors"))

    # order
    if has("order"):
        o = _as_int(data.get("order"), 0)
        kwargs["sort_order"] = max(0, o or 0)

    return kwargs, None


# --------------------------------------------------------------------- public


def category_list(request: HttpRequest):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    cats = Category.objects.all()
    return JsonResponse({"categories": [category_payload(c) for c in cats]})


def product_list(request: HttpRequest):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    qs = Product.objects.select_related("category").prefetch_related("images")
    category = request.GET.get("category")
    if category:
        qs = qs.filter(category_id=category)
    q = (request.GET.get("q") or "").strip()
    if q:
        # Simple contains-search across the textual fields.
        qs = qs.filter(
            Q(name__icontains=q)
            | Q(material__icontains=q)
            | Q(category__name__icontains=q)
            | Q(category__label__icontains=q)
        )
    products = list(qs)
    return JsonResponse(
        {"count": len(products), "products": [product_payload(p) for p in products]}
    )


def product_detail(request: HttpRequest, slug: str):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    product = (
        Product.objects.select_related("category")
        .prefetch_related("images")
        .filter(slug=slug)
        .first()
    )
    if not product:
        return JsonResponse({"error": "Produk tidak ditemukan."}, status=404)
    return JsonResponse({"product": product_payload(product)})


def product_image(request: HttpRequest, image_id: int):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    img = ProductImage.objects.filter(id=image_id).first()
    if not img or not img.image:
        return JsonResponse({"error": "Gambar tidak ditemukan."}, status=404)
    try:
        external_url = img.image.url
    except Exception:
        external_url = ""
    if external_url.startswith(("http://", "https://")):
        response = HttpResponseRedirect(external_url)
        response["Cache-Control"] = "public, max-age=86400"
        return response
    try:
        content_type, _ = mimetypes.guess_type(img.image.name)
        response = FileResponse(img.image, content_type=content_type or "application/octet-stream")
    except (FileNotFoundError, ValueError):
        return JsonResponse({"error": "Berkas gambar tidak tersedia."}, status=404)
    response["Cache-Control"] = "public, max-age=86400"
    return response


# ---------------------------------------------------------------------- admin


def admin_product_list(request: HttpRequest):
    if not _is_admin(request):
        return JsonResponse({"error": "Hanya admin."}, status=403)
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    qs = Product.objects.select_related("category").prefetch_related("images").order_by("sort_order", "slug")
    products = list(qs)
    return JsonResponse(
        {"count": len(products), "products": [product_payload(p, admin=True) for p in products]}
    )


def admin_product_create(request: HttpRequest):
    if not _is_admin(request):
        return JsonResponse({"error": "Hanya admin."}, status=403)
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    kwargs, error = _parse_product(_json_body(request))
    if error:
        return JsonResponse({"error": error}, status=400)
    product = Product.objects.create(**kwargs)
    return JsonResponse({"product": product_payload(product, admin=True)}, status=201)


def admin_product_update(request: HttpRequest, product_id: int):
    if not _is_admin(request):
        return JsonResponse({"error": "Hanya admin."}, status=403)
    if request.method not in ("PATCH", "POST", "PUT"):
        return JsonResponse({"error": "Method not allowed"}, status=405)
    product = Product.objects.filter(id=product_id).first()
    if not product:
        return JsonResponse({"error": "Produk tidak ditemukan."}, status=404)
    kwargs, error = _parse_product(_json_body(request), existing=product)
    if error:
        return JsonResponse({"error": error}, status=400)
    for field, value in kwargs.items():
        setattr(product, field, value)
    product.save()
    product.refresh_from_db()
    return JsonResponse({"product": product_payload(product, admin=True)})


def admin_product_delete(request: HttpRequest, product_id: int):
    if not _is_admin(request):
        return JsonResponse({"error": "Hanya admin."}, status=403)
    if request.method != "DELETE":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    product = Product.objects.filter(id=product_id).first()
    if not product:
        return JsonResponse({"error": "Produk tidak ditemukan."}, status=404)
    for img in product.images.all():
        _delete_image_file(img)
    product.delete()  # cascades to ProductImage rows
    return JsonResponse({"deleted": product_id})


def admin_image_upload(request: HttpRequest, product_id: int):
    if not _is_admin(request):
        return JsonResponse({"error": "Hanya admin."}, status=403)
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    product = Product.objects.filter(id=product_id).first()
    if not product:
        return JsonResponse({"error": "Produk tidak ditemukan."}, status=404)

    upload = request.FILES.get("image")
    if not upload:
        return JsonResponse({"error": "File gambar wajib diunggah (field 'image')."}, status=400)
    err = _validate_upload(upload)
    if err:
        return JsonResponse({"error": err}, status=400)

    color_name = str(request.POST.get("colorName") or request.POST.get("color_name") or "").strip()[:80]
    order = _as_int(request.POST.get("order"), None)
    if order is None:
        # append after existing images for this color
        current_max = product.images.filter(color_name=color_name).aggregate(m=Max("order"))["m"]
        order = (current_max if current_max is not None else -1) + 1
    order = max(0, order)

    img = ProductImage.objects.create(product=product, color_name=color_name, image=upload, order=order)
    return JsonResponse({"image": {"id": img.id, "colorName": img.color_name, "url": image_url(img), "order": img.order}}, status=201)


def admin_image_update(request: HttpRequest, image_id: int):
    if not _is_admin(request):
        return JsonResponse({"error": "Hanya admin."}, status=403)
    if request.method not in ("PATCH", "POST", "PUT"):
        return JsonResponse({"error": "Method not allowed"}, status=405)
    img = ProductImage.objects.filter(id=image_id).first()
    if not img:
        return JsonResponse({"error": "Gambar tidak ditemukan."}, status=404)
    data = _json_body(request)
    if "colorName" in data or "color_name" in data:
        img.color_name = str(data.get("colorName") or data.get("color_name") or "").strip()[:80]
    if "order" in data:
        o = _as_int(data.get("order"), img.order)
        img.order = max(0, o if o is not None else img.order)
    img.save()
    return JsonResponse({"image": {"id": img.id, "colorName": img.color_name, "url": image_url(img), "order": img.order}})


def admin_image_delete(request: HttpRequest, image_id: int):
    if not _is_admin(request):
        return JsonResponse({"error": "Hanya admin."}, status=403)
    if request.method != "DELETE":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    img = ProductImage.objects.filter(id=image_id).first()
    if not img:
        return JsonResponse({"error": "Gambar tidak ditemukan."}, status=404)
    _delete_image_file(img)
    img.delete()
    return JsonResponse({"deleted": image_id})