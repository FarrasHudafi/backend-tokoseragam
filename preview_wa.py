"""Preview the WA message that will be generated for a real order."""
import http.cookiejar
import json
import os
import urllib.parse
import urllib.request

BASE = os.environ.get("API_BASE", "http://localhost:8000")
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@seragambuahhati.id")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

if not ADMIN_PASSWORD:
    raise SystemExit("Set ADMIN_PASSWORD env var before running preview_wa.py")

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

opener.open(f"{BASE}/api/auth/csrf").read()
csrf = next(c.value for c in jar if c.name == "csrftoken")

login_req = urllib.request.Request(
    f"{BASE}/api/auth/login",
    data=json.dumps({"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}).encode(),
    method="POST",
    headers={"Content-Type": "application/json", "X-CSRFToken": csrf, "Origin": BASE},
)
opener.open(login_req).read()

# Get a real order (prefer one with multiple items)
with opener.open(f"{BASE}/api/orders/admin/") as resp:
    d = json.loads(resp.read())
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
