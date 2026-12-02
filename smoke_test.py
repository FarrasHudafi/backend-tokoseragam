"""End-to-end smoke test against the real DB.

Run from backend/ with the venv python:
    .venv\\Scripts\\python.exe smoke_test.py

Exercises: health, customer register -> token, create order (bearer),
admin marks it PAID, and renders the invoice PDF to samples/.

Each request uses a fresh Client() so we exercise the Bearer-token path
(the mechanism the Next.js frontend uses) without session bleed.
"""
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

import json
import pathlib

from django.test import Client

ADMIN_EMAIL = "admin@seragambuahhati.id"


def fresh():
    return Client()


def jpost(path, obj, auth=None):
    c = fresh()
    return c.post(path, data=json.dumps(obj), content_type="application/json", headers=auth or {})


def main():
    outdir = pathlib.Path(__file__).parent / "samples"
    outdir.mkdir(exist_ok=True)

    # 1. health (no auth)
    r = fresh().get("/api/health")
    print(f"[{r.status_code}] GET /api/health -> {r.content.decode()}")
    assert r.status_code == 200, "health failed"

    # 2. register a customer and get its bearer token (isolated client)
    email = f"customer_{os.getpid()}@example.com"
    r = jpost("/api/auth/register", {"name": "Budi Santoso", "email": email, "password": "customer123"})
    print(f"[{r.status_code}] POST /api/auth/register")
    assert r.status_code == 201, f"register failed: {r.content.decode()}"
    body = r.json()
    token = body["token"]
    cust_auth = {"Authorization": f"Bearer {token}"}
    print(f"  customer={body['user']['name']} role={body['user']['role']}; got bearer token")

    # unauthenticated access (fresh client, no session) should be rejected
    r = fresh().get("/api/orders/me")
    assert r.status_code == 401, f"expected 401 for /me without auth, got {r.status_code}"
    print(f"[{r.status_code}] GET /api/orders/me (no auth) -> correctly rejected")

    # 3. create an order via bearer token
    r = jpost(
        "/api/orders/",
        {
            "nama": "Budi Santoso",
            "telepon": "081234567890",
            "sekolah": "SDN Buah Hati 1",
            "alamat": "Jl. Merdeka No. 1, Jakarta Pusat",
            "catatan": "Tambahan bordir nama di kerah.",
            "items": [
                {"slug": "seragam-sd-lengan-pendek", "name": "Seragam SD Lengan Pendek",
                 "color": "Putih/Biru", "size": "140", "qty": 3, "unit_price": 95000},
                {"slug": "rok-smp-pleated", "name": "Rok SMP Pleated",
                 "color": "Biru", "size": "M", "qty": 2, "unit_price": 85000},
            ],
        },
        auth=cust_auth,
    )
    print(f"[{r.status_code}] POST /api/orders/ (with bearer)")
    assert r.status_code == 201, f"create order failed: {r.content.decode()}"
    order = r.json()["order"]
    code = order["code"]
    order_id = order["id"]
    print(f"  order={code} subtotal=Rp{order['subtotal']:,} status={order['status']}")

    # 4. customer reads own order + downloads the (pending) invoice PDF
    c = fresh()
    r = c.get(f"/api/orders/{code}/invoice.pdf", headers=cust_auth)
    assert r.status_code == 200, f"invoice (pending) failed: {r.status_code}"
    pending_pdf = outdir / f"invoice-{code}-PENDING.pdf"
    pending_pdf.write_bytes(r.content)
    print(f"[{r.status_code}] GET invoice ({code}) PENDING -> saved {pending_pdf.name} ({len(r.content)} bytes)")

    # 5. admin marks it PAID, then the PDF becomes proof of payment (LUNAS)
    from accounts.models import User

    admin = User.objects.get(username=ADMIN_EMAIL)
    admin_auth = {"Authorization": f"Bearer {admin.api_token.token}"}
    r = fresh().patch(f"/api/orders/admin/{order_id}/", data=json.dumps({"status": "PAID", "ongkir": 0}),
                      content_type="application/json", headers=admin_auth)
    print(f"[{r.status_code}] PATCH /api/orders/admin/{order_id}/ (mark PAID)")
    assert r.status_code == 200, f"admin update failed: {r.content.decode()}"

    c = fresh()
    r = c.get(f"/api/orders/{code}/invoice.pdf", headers=admin_auth)
    assert r.status_code == 200, "invoice (paid) failed"
    paid_pdf = outdir / f"invoice-{code}-PAID.pdf"
    paid_pdf.write_bytes(r.content)
    print(f"[{r.status_code}] GET invoice ({code}) PAID -> saved {paid_pdf.name} ({len(r.content)} bytes)")

    print("\nSMOKE TEST PASSED. Open the two PDFs in samples/ to see the branding.")


if __name__ == "__main__":
    main()
