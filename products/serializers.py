"""Payload builders that shape DB rows into the JSON contract the frontend expects.

The frontend ``Product`` / ``Category`` interfaces (src/data/catalog.ts) use
camelCase keys; these helpers map snake_case model fields accordingly. Image
URLs point at the serving endpoint ``/api/products/images/<id>/`` so they flow
through the existing same-origin Next.js proxy.
"""
from .models import Category, Product, ProductImage

IMAGE_URL_PREFIX = "/api/products/images"


def image_url(image: ProductImage) -> str:
    try:
        raw = image.image.url if image.image else ""
    except Exception:
        raw = ""
    if raw.startswith(("http://", "https://")):
        return raw
    return f"{IMAGE_URL_PREFIX}/{image.id}/"


def category_payload(cat: Category) -> dict:
    return {
        "id": cat.slug,
        "name": cat.name,
        "label": cat.label,
        "blurb": cat.blurb,
        "art": cat.art,
        "color": cat.color,
    }


def _images_map(product: Product) -> dict:
    """Group a product's images by color name -> ordered list of URLs."""
    result: dict[str, list[str]] = {}
    for img in product.images.all():  # ordered by (order, id) via Meta
        result.setdefault(img.color_name, []).append(image_url(img))
    return result


def product_payload(product: Product, *, admin: bool = False) -> dict:
    data = {
        "slug": product.slug,
        "name": product.name,
        "categoryId": product.category_id,
        "type": product.type,
        "gender": product.gender,
        "price": product.price,
        "compareAt": product.compare_at,
        "colors": product.colors or [],
        "sizes": product.sizes or [],
        "soldOut": product.sold_out or [],
        "badge": product.badge or None,
        "material": product.material,
        "details": product.details or [],
        "order": product.sort_order,
        "accent": product.accent or None,
        "images": _images_map(product),
    }
    if admin:
        data["id"] = product.id
        data["imageList"] = [
            {
                "id": img.id,
                "colorName": img.color_name,
                "url": image_url(img),
                "order": img.order,
            }
            for img in product.images.all()
        ]
    return data