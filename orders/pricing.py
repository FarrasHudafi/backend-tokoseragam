"""Server-side authoritative catalogue prices.

The backend intentionally has no product database, so this table is the single
source of truth for order pricing: product names and unit prices sent by the
client are ignored and order totals are always recomputed from these values.

MIRRORED from the frontend catalogue (toko-seragam/src/data/catalog.ts).
When a product or price changes there, update this table in the same commit.
Prices are whole rupiah (IDR).
"""

# slug -> (display name, unit price in rupiah)
CATALOG_PRICES: dict[str, tuple[str, int]] = {
    "kemeja-sd-putih-lengan-pendek": ("Kemeja SD Putih Lengan Pendek", 75000),
    "celana-pendek-merah-sd": ("Celana Pendek Merah SD", 70000),
    "rok-merah-sd-rempel": ("Rok Merah SD Rempel", 84000),
    "setelan-sd-lengkap-putra": ("Setelan SD Lengkap Putra", 145000),
    "setelan-sd-lengkap-putri": ("Setelan SD Lengkap Putri", 155000),
    "kemeja-sd-lengan-panjang": ("Kemeja SD Lengan Panjang", 78000),
    "kemeja-smp-putih-saku": ("Kemeja SMP Putih Saku", 85000),
    "celana-panjang-biru-smp": ("Celana Panjang Biru SMP", 95000),
    "rok-biru-smp-lipit": ("Rok Biru SMP Lipit", 92000),
    "blus-smp-putih-lengan-panjang": ("Blus SMP Putih Lengan Panjang", 89000),
    "setelan-smp-lengkap": ("Setelan SMP Lengkap", 175000),
    "kemeja-sma-putih-slim": ("Kemeja SMA Putih Slim", 99000),
    "celana-panjang-abu-sma": ("Celana Panjang Abu-abu SMA", 110000),
    "rok-abu-sma-span": ("Rok Abu-abu SMA Span", 105000),
    "blus-sma-putih-lengan-panjang": ("Blus SMA Putih Lengan Panjang", 99000),
    "setelan-sma-lengkap": ("Setelan SMA Lengkap", 199000),
    "setelan-pramuka-siaga": ("Setelan Pramuka Siaga", 120000),
    "setelan-pramuka-penggalang": ("Setelan Pramuka Penggalang", 135000),
    "kemeja-pramuka-penegak": ("Kemeja Pramuka Penegak", 98000),
    "kaos-olahraga-sd": ("Kaos Olahraga SD", 55000),
    "kaos-olahraga-smp-sma": ("Kaos Olahraga SMP / SMA", 65000),
    "celana-training-sekolah": ("Celana Training Sekolah", 89000),
    "jaket-olahraga-sekolah": ("Jaket Olahraga Sekolah", 159000),
    "kemeja-batik-sekolah": ("Kemeja Batik Sekolah", 95000),
    "batik-sekolah-lengan-panjang": ("Batik Sekolah Lengan Panjang", 105000),
    "dasi-sekolah-merah": ("Dasi Sekolah Merah", 15000),
    "dasi-sekolah-abu": ("Dasi Sekolah Abu-abu", 15000),
    "topi-sekolah": ("Topi Sekolah", 25000),
    "sabuk-sekolah": ("Sabuk Sekolah", 20000),
    "kerudung-segi-empat-putih": ("Kerudung Segi Empat Putih", 35000),
    "kerudung-instan-sekolah": ("Kerudung Instan Sekolah", 45000),
}


def catalog_price(slug: str):
    """Return ``(name, unit_price)`` for a known slug, or ``None``."""
    return CATALOG_PRICES.get(slug)