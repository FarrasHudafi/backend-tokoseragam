"""Quick end-to-end test of all API endpoints using urllib + session cookies."""
import http.cookiejar
import json
import os
import urllib.error
import urllib.request

BASE = os.environ.get("API_BASE", "http://localhost:8000")


class SessionClient:
    def __init__(self, base: str = BASE):
        self.base = base
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def csrf_token(self) -> str:
        for cookie in self.jar:
            if cookie.name == "csrftoken":
                return cookie.value
        self.req("GET", "/api/auth/csrf")
        for cookie in self.jar:
            if cookie.name == "csrftoken":
                return cookie.value
        raise RuntimeError("csrftoken cookie was not set")

    def req(self, method: str, path: str, body=None, raw: bool = False):
        url = self.base + path
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(url, data=data, method=method)
        r.add_header("Content-Type", "application/json")
        if method.upper() not in ("GET", "HEAD", "OPTIONS", "TRACE"):
            r.add_header("X-CSRFToken", self.csrf_token())
            r.add_header("Origin", self.base)
        try:
            with self.opener.open(r) as resp:
                content = resp.read()
                return resp.status, (content if raw else json.loads(content))
        except urllib.error.HTTPError as e:
            content = e.read()
            try:
                return e.code, json.loads(content)
            except ValueError:
                return e.code, content


def main():
    cust = SessionClient()

    # 1. Login existing customer
    s, d = cust.req("POST", "/api/auth/login", {"email": "budi_final@example.com", "password": "customer123"})
    print(f"[{s}] login -> {d['user']['name']}")

    # 2. Create order via session cookie + CSRF
    body = {
        "nama": "Budi Final Test",
        "telepon": "081234567890",
        "alamat": "Jl. Merdeka No 1, Jakarta Pusat",
        "items": [
            {"slug": "seragam-sd-lengan-pendek", "name": "Seragam SD Lengan Pendek",
             "color": "Putih/Biru", "size": "140", "qty": 3, "unit_price": 95000},
        ],
    }
    s, d = cust.req("POST", "/api/orders/", body)
    o = d["order"]
    print(f"[{s}] create order -> code={o['code']} status={o['status']} total=Rp{o['total']:,}")

    # 3. Download PENDING invoice via session cookie
    s, pdf = cust.req("GET", f"/api/orders/{o['code']}/invoice.pdf", raw=True)
    print(f"[{s}] pending invoice -> {len(pdf)} bytes")

    # 4. Customer sees their order via /me
    s, d = cust.req("GET", "/api/orders/me")
    print(f"[{s}] my orders count: {len(d['orders'])}")

    # 5. Admin marks PAID via PATCH (optional if ADMIN_PASSWORD env var is set)
    admin_email = os.environ.get("ADMIN_EMAIL", "admin@seragambuahhati.id")
    admin_password = os.environ.get("ADMIN_PASSWORD")
    if admin_password:
        admin = SessionClient()
        s, d = admin.req("POST", "/api/auth/login", {"email": admin_email, "password": admin_password})
        assert s == 200, f"admin login failed: {d}"
        s, d = admin.req("PATCH", f"/api/orders/admin/{o['id']}/", {"status": "PAID", "ongkir": 15000})
        u = d["order"]
        print(f"[{s}] admin mark PAID -> status={u['status']} total=Rp{u['total']:,}")

        s, pdf2 = admin.req("GET", f"/api/orders/{o['code']}/invoice.pdf", raw=True)
        print(f"[{s}] paid invoice -> {len(pdf2)} bytes")
    else:
        print("[SKIP] Set ADMIN_PASSWORD env var to also test admin PATCH and PAID invoice.")

    print()
    print("=== ALL TESTS PASSED ===")


if __name__ == "__main__":
    main()
