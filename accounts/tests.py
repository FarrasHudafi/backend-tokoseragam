import json
import re
from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from orders.models import Order, OrderItem

from .models import EmailVerificationCode, StoreSettings, User


class AdminAccountsAndSettingsTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin@test.local",
            email="admin@test.local",
            password="AdminPassword123!",
            first_name="Admin",
            last_name="Utama",
            role=User.Role.ADMIN,
        )
        self.customer = User.objects.create_user(
            username="budi@test.local",
            email="budi@test.local",
            password="CustomerPassword123!",
            first_name="Budi",
            last_name="Santoso",
            role=User.Role.CUSTOMER,
        )
        self.order = Order.objects.create(
            user=self.customer,
            status=Order.Status.PAID,
            nama="Budi Santoso",
            telepon="081234567890",
            sekolah="SDN 1 Semarang",
            alamat="Jl. Pemuda No. 10",
            subtotal=150000,
            ongkir=10000,
            total=160000,
        )
        OrderItem.objects.create(
            order=self.order,
            product_slug="kemeja-sd-putih",
            name="Kemeja SD Putih",
            color="Putih",
            size="26",
            qty=2,
            unit_price=75000,
        )

    def _login(self, email: str, password: str) -> Client:
        c = Client()
        res = c.post(
            "/api/auth/login",
            data=json.dumps({"email": email, "password": password}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
        return c

    def test_profile_update_and_change_password(self):
        c = self._login("admin@test.local", "AdminPassword123!")

        res = c.patch(
            "/api/auth/me",
            data=json.dumps({"name": "Admin Buah Hati"}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["user"]["name"], "Admin Buah Hati")

        # Wrong current password rejected
        bad = c.post(
            "/api/auth/change-password",
            data=json.dumps({"currentPassword": "WrongPassword123!", "newPassword": "NewAdminPassword123!"}),
            content_type="application/json",
        )
        self.assertEqual(bad.status_code, 400)

        # Valid password change preserves session
        ok = c.post(
            "/api/auth/change-password",
            data=json.dumps({"currentPassword": "AdminPassword123!", "newPassword": "NewAdminPassword123!"}),
            content_type="application/json",
        )
        self.assertEqual(ok.status_code, 200)

        still_me = c.get("/api/auth/me")
        self.assertEqual(still_me.status_code, 200)

        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password("NewAdminPassword123!"))

    def test_admin_customers_list_and_guards(self):
        # Customer forbidden
        cust_client = self._login("budi@test.local", "CustomerPassword123!")
        self.assertEqual(cust_client.get("/api/auth/admin/customers/").status_code, 403)

        # Admin list includes spending stats & recentOrders
        admin_client = self._login("admin@test.local", "AdminPassword123!")
        res = admin_client.get("/api/auth/admin/customers/")
        self.assertEqual(res.status_code, 200)
        customers = res.json()["customers"]
        budi = next(x for x in customers if x["email"] == "budi@test.local")
        self.assertEqual(budi["orderCount"], 1)
        self.assertEqual(budi["paidCount"], 1)
        self.assertEqual(budi["totalSpent"], 160000)
        self.assertEqual(budi["totalPcs"], 2)
        self.assertEqual(budi["latestSchool"], "SDN 1 Semarang")
        self.assertEqual(len(budi["recentOrders"]), 1)

        # Admin cannot deactivate or demote self
        self_deactivate = admin_client.patch(
            f"/api/auth/admin/customers/{self.admin.id}/",
            data=json.dumps({"isActive": False}),
            content_type="application/json",
        )
        self.assertEqual(self_deactivate.status_code, 400)

        self_demote = admin_client.patch(
            f"/api/auth/admin/customers/{self.admin.id}/",
            data=json.dumps({"role": "customer"}),
            content_type="application/json",
        )
        self.assertEqual(self_demote.status_code, 400)

        # Admin can rename, deactivate, reactivate, and promote customer
        upd = admin_client.patch(
            f"/api/auth/admin/customers/{self.customer.id}/",
            data=json.dumps({"name": "Budi Santoso Updated", "isActive": False}),
            content_type="application/json",
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["customer"]["name"], "Budi Santoso Updated")
        self.assertFalse(upd.json()["customer"]["isActive"])

        promote = admin_client.patch(
            f"/api/auth/admin/customers/{self.customer.id}/",
            data=json.dumps({"isActive": True, "role": "admin"}),
            content_type="application/json",
        )
        self.assertEqual(promote.status_code, 200)
        self.assertTrue(promote.json()["customer"]["isAdmin"])

    def test_store_settings_public_and_admin_update(self):
        # Public read returns default singleton
        anon = Client()
        pub = anon.get("/api/auth/store-settings")
        self.assertEqual(pub.status_code, 200)
        self.assertEqual(pub.json()["settings"]["name"], StoreSettings.get_solo().name)

        # Customer forbidden on admin endpoint
        cust_client = self._login("budi@test.local", "CustomerPassword123!")
        self.assertEqual(cust_client.get("/api/auth/admin/store-settings/").status_code, 403)

        # Admin update persists & normalizes WA
        admin_client = self._login("admin@test.local", "AdminPassword123!")
        upd = admin_client.patch(
            "/api/auth/admin/store-settings/",
            data=json.dumps(
                {
                    "name": "Seragam Buah Hati Semarang",
                    "whatsapp": "0812-2222-3333",
                    "freeShippingMinQty": 5,
                    "bankInfo": "BCA 1234567890 a.n. Toko Buah Hati",
                    "socials": {
                        "instagram": "https://instagram.com/seragambuahhati",
                        "facebook": "",
                        "tiktok": "",
                    },
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(upd.status_code, 200)
        data = upd.json()["settings"]
        self.assertEqual(data["name"], "Seragam Buah Hati Semarang")
        self.assertEqual(data["whatsapp"], "6281222223333")
        self.assertEqual(data["freeShippingMinQty"], 5)
        self.assertEqual(data["bankInfo"], "BCA 1234567890 a.n. Toko Buah Hati")

        # Invalid URL rejected
        bad_url = admin_client.patch(
            "/api/auth/admin/store-settings/",
            data=json.dumps({"socials": {"instagram": "javascript:alert(1)"}}),
            content_type="application/json",
        )
        self.assertEqual(bad_url.status_code, 400)

        # Admin orders list includes userId & userEmail
        orders_res = admin_client.get("/api/orders/admin/")
        self.assertEqual(orders_res.status_code, 200)
        first_order = orders_res.json()["orders"][0]
        self.assertEqual(first_order["userId"], self.customer.id)
        self.assertEqual(first_order["userEmail"], "budi@test.local")

    @override_settings(GOOGLE_CLIENT_ID="test-google-client-id.apps.googleusercontent.com")
    def test_google_login_flow_and_guards(self):
        c = Client()

        # Public config exposes Google Client ID
        cfg = c.get("/api/auth/config")
        self.assertEqual(cfg.status_code, 200)
        self.assertEqual(
            cfg.json()["googleClientId"],
            "test-google-client-id.apps.googleusercontent.com",
        )

        # New customer created & signed in via verified Google token
        with patch(
            "accounts.views.id_token.verify_oauth2_token",
            return_value={
                "email": "siti.baru@gmail.com",
                "email_verified": True,
                "given_name": "Siti",
                "family_name": "Rahma",
                "name": "Siti Rahma",
            },
        ):
            res = c.post(
                "/api/auth/google",
                data=json.dumps({"credential": "fake-valid-jwt"}),
                content_type="application/json",
            )
        self.assertEqual(res.status_code, 200)
        payload = res.json()["user"]
        self.assertEqual(payload["email"], "siti.baru@gmail.com")
        self.assertEqual(payload["name"], "Siti Rahma")
        self.assertFalse(payload["isAdmin"])
        self.assertEqual(c.get("/api/auth/me").status_code, 200)
        created_user = User.objects.get(email="siti.baru@gmail.com")
        self.assertFalse(created_user.has_usable_password())

        # Unverified Google email rejected
        with patch(
            "accounts.views.id_token.verify_oauth2_token",
            return_value={"email": "unverified@gmail.com", "email_verified": False},
        ):
            unv = Client().post(
                "/api/auth/google",
                data=json.dumps({"credential": "fake-unverified"}),
                content_type="application/json",
            )
        self.assertEqual(unv.status_code, 400)

        # Deactivated existing user cannot sign in via Google
        self.customer.is_active = False
        self.customer.save(update_fields=["is_active"])
        with patch(
            "accounts.views.id_token.verify_oauth2_token",
            return_value={"email": "budi@test.local", "email_verified": True, "name": "Budi"},
        ):
            blocked = Client().post(
                "/api/auth/google",
                data=json.dumps({"credential": "fake-deactivated"}),
                content_type="application/json",
            )
        self.assertEqual(blocked.status_code, 403)

        # Invalid token rejected with 401
        with patch(
            "accounts.views.id_token.verify_oauth2_token",
            side_effect=ValueError("Invalid token"),
        ):
            invalid = Client().post(
                "/api/auth/google",
                data=json.dumps({"credential": "bad-jwt"}),
                content_type="application/json",
            )
        self.assertEqual(invalid.status_code, 401)

    @override_settings(
        EMAIL_VERIFICATION_REQUIRED=True,
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_email_otp_registration_verification_and_resend(self):
        c = Client()
        mail.outbox.clear()

        # 1. Register creates unverified customer & sends 6-digit OTP email
        reg = c.post(
            "/api/auth/register",
            data=json.dumps(
                {
                    "name": "Rina Putri",
                    "email": "rina.otp@example.com",
                    "password": "StrongPassword123!",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(reg.status_code, 200)
        self.assertTrue(reg.json()["requiresVerification"])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["rina.otp@example.com"])

        m = re.search(r"(\d{6})", mail.outbox[0].subject)
        self.assertIsNotNone(m)
        otp_code = m.group(1)

        created = User.objects.get(email="rina.otp@example.com")
        self.assertFalse(created.email_verified)

        # 2. Unverified account is blocked from email/password login (403 EMAIL_NOT_VERIFIED)
        blocked_login = c.post(
            "/api/auth/login",
            data=json.dumps(
                {"email": "rina.otp@example.com", "password": "StrongPassword123!"}
            ),
            content_type="application/json",
        )
        self.assertEqual(blocked_login.status_code, 403)
        self.assertEqual(blocked_login.json()["code"], "EMAIL_NOT_VERIFIED")
        self.assertEqual(c.get("/api/auth/me").status_code, 401)

        # 3. Resend blocked during 60s cooldown
        too_soon = c.post(
            "/api/auth/resend-verification",
            data=json.dumps({"email": "rina.otp@example.com"}),
            content_type="application/json",
        )
        self.assertEqual(too_soon.status_code, 429)
        self.assertGreater(too_soon.json()["retryAfter"], 0)

        # 4. Wrong OTP rejected & increments attempt counter
        wrong_code = "000000" if otp_code != "000000" else "111111"
        bad_verify = c.post(
            "/api/auth/verify-email",
            data=json.dumps({"email": "rina.otp@example.com", "code": wrong_code}),
            content_type="application/json",
        )
        self.assertEqual(bad_verify.status_code, 400)
        self.assertEqual(EmailVerificationCode.objects.get(user=created).attempts, 1)

        # 5. Simulate cooldown elapsed -> resend issues a fresh OTP & invalidates old one
        EmailVerificationCode.objects.filter(user=created).update(
            created_at=timezone.now() - timedelta(seconds=65)
        )
        resent = c.post(
            "/api/auth/resend-verification",
            data=json.dumps({"email": "rina.otp@example.com"}),
            content_type="application/json",
        )
        self.assertEqual(resent.status_code, 200)
        self.assertEqual(len(mail.outbox), 2)
        new_code = re.search(r"(\d{6})", mail.outbox[1].subject).group(1)

        # Old code no longer accepted (unless identical by 1-in-1M chance)
        if otp_code != new_code:
            stale = c.post(
                "/api/auth/verify-email",
                data=json.dumps({"email": "rina.otp@example.com", "code": otp_code}),
                content_type="application/json",
            )
            self.assertEqual(stale.status_code, 400)

        # 6. Correct fresh OTP verifies email & logs customer in immediately
        verified = c.post(
            "/api/auth/verify-email",
            data=json.dumps({"email": "rina.otp@example.com", "code": f"{new_code[:3]} {new_code[3:]}"}),
            content_type="application/json",
        )
        self.assertEqual(verified.status_code, 200)
        self.assertTrue(verified.json()["user"]["emailVerified"])
        self.assertEqual(c.get("/api/auth/me").status_code, 200)

        # 7. Replay of consumed OTP fails
        replay = Client().post(
            "/api/auth/verify-email",
            data=json.dumps({"email": "rina.otp@example.com", "code": new_code}),
            content_type="application/json",
        )
        self.assertEqual(replay.status_code, 400)

    @override_settings(
        EMAIL_VERIFICATION_REQUIRED=True,
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        GOOGLE_CLIENT_ID="test-google-client-id.apps.googleusercontent.com",
    )
    def test_google_login_auto_verifies_unverified_account(self):
        unverified = User.objects.create_user(
            username="dina.unv@gmail.com",
            email="dina.unv@gmail.com",
            password="StrongPassword123!",
            role=User.Role.CUSTOMER,
            email_verified=False,
        )
        c = Client()
        with patch(
            "accounts.views.id_token.verify_oauth2_token",
            return_value={
                "email": "dina.unv@gmail.com",
                "email_verified": True,
                "name": "Dina",
            },
        ):
            res = c.post(
                "/api/auth/google",
                data=json.dumps({"credential": "valid-jwt"}),
                content_type="application/json",
            )
        self.assertEqual(res.status_code, 200)
        unverified.refresh_from_db()
        self.assertTrue(unverified.email_verified)
