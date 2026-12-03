"""End-to-end smoke test against the real DB.

Run from backend/ with the venv python:
    .venv\\Scripts\\python.exe smoke_test.py

Exercises: health, CSRF rejection, customer register -> HttpOnly session cookie,
create order, logout clearing session, admin marks order PAID, and invoice PDF.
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
    return Client(enforce_csrf_checks=True)


def csrf_headers(client: Client) -> dict[str, str]:
    r = client.get("/api/auth/csrf")
    assert r.status_code == 200, f"csrf endpoint failed: {r.status_code}"
    assert "csrftoken" in client.cookies, "csrftoken cookie not set"
    return {"X-CSRFToken": client.cookies["csrftoken"].value}


def jpost(client: Client, path: str, obj: dict, headers: dict | None = None):
    return client.post(path, data=json.dumps(obj), content_type="application/json", headers=headers or {})


def main():
    outdir = pathlib.Path(__file__).parent / "samples"
    outdir.mkdir(exist_ok=True)

    # 1. health (no auth)
    r = fresh().get("/api/health")
    print(f"[{r.status_code}] GET /api/health -> {r.content.decode()}")
    assert r.status_code == 200, "health failed"

    # 2. CSRF protection check: POST without CSRF token must be rejected
    email = f"customer_{os.getpid()}@example.com"
    r = jpost(fresh(), "/api/auth/register", {"name": "Budi Santoso", "email": email, "password": "customer123"})
    assert r.status_code == 403, f"expected 403 without CSRF token, got {r.status_code}"
    print(f"[{r.status_code}] POST /api/auth/register (no CSRF) -> correctly rejected")

    # 3. register a customer and get HttpOnly session cookie
    cust = fresh()
    r = jpost(
        cust,
        "/api/auth/register",
        {"name": "Budi Santoso", "email": email, "password": "customer123"},
        headers=csrf_headers(cust),
    )
    print(f"[{r.status_code}] POST /api/auth/register (with CSRF)")
    assert r.status_code == 201, f"register failed: {r.content.decode()}"
    body = r.json()
    assert "token" not in body, "unexpected token in response body"
    assert cust.cookies["sessionid"]["httponly"], "sessionid cookie must be HttpOnly"
    print(f"  customer={body['user']['name']} role={body['user']['role']}; got HttpOnly sessionid")

    # unauthenticated access (fresh client, no session) should be rejected
    r = fresh().get("/api/orders/me")
    assert r.status_code == 401, f"expected 401 for /me without auth, got {r.status_code}"
    print(f"[{r.status_code}] GET /api/orders/me (no auth) -> correctly rejected")

    # 4. create an order via session cookie + CSRF
    r = jpost(
        cust,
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
        headers=csrf_headers(cust),
    )
    print(f"[{r.status_code}] POST /api/orders/ (with session + CSRF)")
    assert r.status_code == 201, f"create order failed: {r.content.decode()}"
    order = r.json()["order"]
    code = order["code"]
    order_id = order["id"]
    print(f"  order={code} subtotal=Rp{order['subtotal']:,} status={order['status']}")

    # 5. customer downloads the (pending) invoice PDF via session cookie (no ?token=)
    r = cust.get(f"/api/orders/{code}/invoice.pdf")
    assert r.status_code == 200, f"invoice (pending) failed: {r.status_code}"
    pending_pdf = outdir / f"invoice-{code}-PENDING.pdf"
    pending_pdf.write_bytes(r.content)
    print(f"[{r.status_code}] GET invoice ({code}) PENDING -> saved {pending_pdf.name} ({len(r.content)} bytes)")

    # 6. customer logout clears session
    r = jpost(cust, "/api/auth/logout", {}, headers=csrf_headers(cust))
    assert r.status_code == 200, f"logout failed: {r.status_code}"
    r = cust.get("/api/orders/me")
    assert r.status_code == 401, f"expected 401 after logout, got {r.status_code}"
    print(f"[{r.status_code}] GET /api/orders/me (after logout) -> session cleared")

    # 7. admin marks it PAID, then the PDF becomes proof of payment (LUNAS)
    from accounts.models import User

    admin = User.objects.get(username=ADMIN_EMAIL)
    admin_client = fresh()
    admin_client.force_login(admin)
    r = admin_client.patch(
        f"/api/orders/admin/{order_id}/",
        data=json.dumps({"status": "PAID", "ongkir": 0}),
        content_type="application/json",
        headers=csrf_headers(admin_client),
    )
    print(f"[{r.status_code}] PATCH /api/orders/admin/{order_id}/ (mark PAID)")
    assert r.status_code == 200, f"admin update failed: {r.content.decode()}"

    r = admin_client.get(f"/api/orders/{code}/invoice.pdf")
    assert r.status_code == 200, "invoice (paid) failed"
    paid_pdf = outdir / f"invoice-{code}-PAID.pdf"
    paid_pdf.write_bytes(r.content)
    print(f"[{r.status_code}] GET invoice ({code}) PAID -> saved {paid_pdf.name} ({len(r.content)} bytes)")

    print("\nSMOKE TEST PASSED. Open the two PDFs in samples/ to see the branding.")


if __name__ == "__main__":
    main()
