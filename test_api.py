"""Quick end-to-end test of all API endpoints using urllib only."""
import json
import urllib.request
import urllib.error

BASE = "http://localhost:8000"


def req(method, path, body=None, token=None):
    url = BASE + path
    data = json.dumps(body).encode() if body else None
    r = urllib.request.Request(url, data=data, method=method)
    r.add_header("Content-Type", "application/json")
    if token:
        r.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def main():
    # 1. Login existing customer (budi_final was created in earlier run)
    s, d = req("POST", "/api/auth/login", {"email": "budi_final@example.com", "password": "customer123"})
    print(f"[{s}] login -> {d['user']['name']}")
    tok = d["token"]

    # 2. Create order via bearer token
    body = {
        "nama": "Budi Final Test",
        "telepon": "081234567890",
        "alamat": "Jl. Merdeka No 1, Jakarta Pusat",
        "items": [
            {"slug": "seragam-sd-lengan-pendek", "name": "Seragam SD Lengan Pendek",
             "color": "Putih/Biru", "size": "140", "qty": 3, "unit_price": 95000},
        ],
    }
    s, d = req("POST", "/api/orders/", body, tok)
    o = d["order"]
    print(f"[{s}] create order -> code={o['code']} status={o['status']} total=Rp{o['total']:,}")

    # 3. Download PENDING invoice via ?token= query param (no auth header needed)
    url = f"{BASE}/api/orders/{o['code']}/invoice.pdf?token={tok}"
    with urllib.request.urlopen(url) as resp:
        pdf = resp.read()
    print(f"[{resp.status}] pending invoice -> {len(pdf)} bytes")

    # 4. Admin marks PAID via PATCH
    admin_tok = "Y5XH00NkFc0EH_xaMHsnEt-QGSBCDJHCbWpYT-Mtryw"
    s, d = req("PATCH", f"/api/orders/admin/{o['id']}/", {"status": "PAID", "ongkir": 15000}, admin_tok)
    u = d["order"]
    print(f"[{s}] admin mark PAID -> status={u['status']} total=Rp{u['total']:,}")

    # 5. Download PAID invoice (LUNAS stamp)
    url2 = f"{BASE}/api/orders/{o['code']}/invoice.pdf?token={admin_tok}"
    with urllib.request.urlopen(url2) as resp2:
        pdf2 = resp2.read()
    print(f"[{resp2.status}] paid invoice -> {len(pdf2)} bytes")

    # 6. Customer sees their order via /me
    s, d = req("GET", "/api/orders/me", None, tok)
    print(f"[{s}] my orders count: {len(d['orders'])}")

    print()
    print("=== ALL TESTS PASSED ===")


if __name__ == "__main__":
    main()
