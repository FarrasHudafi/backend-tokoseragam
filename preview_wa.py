"""Preview the WA message that will be generated for a real order."""
import json
import urllib.request

ADMIN_TOKEN = "Y5XH00NkFc0EH_xaMHsnEt-QGSBCDJHCbWpYT-Mtryw"

def fetch(url: str, token: str | None = None) -> dict:
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())

# Get a real order (prefer one with multiple items)
d = fetch("http://localhost:8000/api/orders/admin/", ADMIN_TOKEN)
orders = d["orders"]
order = next((o for o in orders if len(o["items"]) >= 2), orders[0]) if orders else None

if not order:
    print("No orders found.")
    exit()

total_qty = sum(it["qty"] for it in order["items"])

# Build the itemized block
lines = []
for i, it in enumerate(order["items"], 1):
    lines.append(f"{i}. {it['name']}")
    lines.append(f"   Warna: {it['color']} | Ukuran: {it['size']} | Jumlah: {it['qty']}")
    lines.append(f"   Rp {it['unitPrice']:,} x {it['qty']} = Rp {it['unitPrice']*it['qty']:,}")
    lines.append("")

items_block = "\n".join(lines).rstrip()

wa_msg = "\n".join([
    f"Halo Seragam Buah Hati, saya {order['nama']}.",
    f"Kode pesanan: {order['code']}",
    "",
    items_block,
    "",
    f"Total {total_qty} pcs: Rp {order['total']:,}",
    "",
    f"Nama : {order['nama']}",
    f"No. HP : {order['telepon'] or '(belum diisi)'}",
    f"Alamat : {order['alamat'] or '(belum diisi)'}",
    "",
    "Mohon info rekening / cara pembayaran. Terima kasih.",
])

print("=" * 50)
print("PESAN WA YANG AKAN DIKIRIM")
print("=" * 50)
print(wa_msg)
print()
print(f"URL: https://wa.me/6282258690288?text={urllib.parse.quote(wa_msg)}")
