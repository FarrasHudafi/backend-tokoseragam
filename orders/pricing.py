"""Server-side authoritative catalogue prices.

Prices and product names are read from the ``products`` database (the single
source of truth). The client-sent name/price fields are ignored; order totals
are always recomputed from the DB values.

Historically this module mirrored a hardcoded table from the frontend
catalogue. That table is gone — the catalog now lives in the database and is
managed through the /admin/produk dashboard.
"""


def catalog_price(slug: str):
    """Return ``(name, unit_price)`` for a known slug, or ``None``."""
    # Imported lazily to avoid app-registry ordering issues at import time.
    from products.models import Product

    row = Product.objects.filter(slug=slug).values_list("name", "price").first()
    if row is None:
        return None
    return (row[0], row[1])