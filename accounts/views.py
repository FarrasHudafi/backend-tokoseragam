import json
import logging
import re

from django.conf import settings
from django.contrib.auth import (
    authenticate,
    login,
    logout as auth_logout,
    update_session_auth_hash,
)
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator, validate_email
from django.db import transaction
from django.db.models import F, Prefetch, Q
from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from orders.models import Order

from .emails import (
    OTP_EXPIRY_MINUTES,
    OTP_MAX_ATTEMPTS,
    OTP_RESEND_COOLDOWN_SECONDS,
    cooldown_remaining_seconds,
    is_email_verification_required,
    issue_and_send_otp,
    verify_otp_hash,
)
from .models import EmailVerificationCode, ShippingAddress, StoreSettings, User
from .throttling import (
    LOGIN_LIMIT,
    LOGIN_WINDOW,
    REGISTER_LIMIT,
    REGISTER_WINDOW,
    RESEND_OTP_IP_LIMIT,
    RESEND_OTP_IP_WINDOW,
    RESEND_OTP_LIMIT,
    RESEND_OTP_WINDOW,
    VERIFY_OTP_LIMIT,
    VERIFY_OTP_WINDOW,
    client_ip,
    is_throttled,
    record_attempt,
)

logger = logging.getLogger(__name__)


def _json_body(request: HttpRequest) -> dict:
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return {}


def _split_name(full_name: str, fallback: str) -> tuple[str, str]:
    parts = [p for p in full_name.strip().split() if p]
    first = parts[0] if parts else fallback
    last = " ".join(parts[1:]) if len(parts) > 1 else ""
    return first[:150], last[:150]


def _user_payload(user: User) -> dict:
    full = f"{user.first_name} {user.last_name}".strip()
    return {
        "id": user.id,
        "email": user.email or "",
        "name": full or user.username,
        "role": user.role,
        "isAdmin": user.is_admin(),
        "emailVerified": bool(user.email_verified),
    }


def _address_payload(addr: ShippingAddress) -> dict:
    return {
        "id": addr.id,
        "label": addr.label,
        "nama": addr.nama,
        "telepon": addr.telepon,
        "sekolah": addr.sekolah,
        "alamat": addr.alamat,
        "isDefault": bool(addr.is_default),
        "createdAt": addr.created_at.isoformat() if addr.created_at else None,
        "updatedAt": addr.updated_at.isoformat() if addr.updated_at else None,
    }


def _user_addresses_payload(user: User) -> list[dict]:
    qs = ShippingAddress.objects.filter(user=user).order_by("-is_default", "-updated_at")
    return [_address_payload(a) for a in qs]


def _store_settings_payload(s: StoreSettings) -> dict:
    return {
        "name": s.name,
        "tagline": s.tagline,
        "whatsapp": s.whatsapp,
        "whatsappDisplay": s.whatsapp_display,
        "email": s.email,
        "address": s.address,
        "hours": s.hours,
        "freeShippingMinQty": s.free_shipping_min_qty,
        "bankInfo": s.bank_info,
        "socials": {
            "instagram": s.instagram,
            "facebook": s.facebook,
            "tiktok": s.tiktok,
        },
        "updatedAt": s.updated_at.isoformat() if s.updated_at else None,
    }


def _customer_payload(user: User) -> dict:
    full = f"{user.first_name} {user.last_name}".strip()
    orders = list(user.orders.all())
    orders.sort(key=lambda o: o.created_at, reverse=True)

    paid_count = 0
    pending_count = 0
    confirmed_count = 0
    rejected_count = 0
    total_spent = 0
    total_pcs = 0

    for o in orders:
        if o.status == Order.Status.PAID:
            paid_count += 1
            total_spent += o.total
        elif o.status == Order.Status.PENDING:
            pending_count += 1
        elif o.status == Order.Status.CONFIRMED:
            confirmed_count += 1
        elif o.status == Order.Status.REJECTED:
            rejected_count += 1

        if o.status != Order.Status.REJECTED:
            total_pcs += sum(it.qty for it in o.items.all())

    latest = orders[0] if orders else None

    return {
        "id": user.id,
        "email": user.email or user.username,
        "name": full or user.username,
        "role": user.role,
        "isAdmin": user.is_admin(),
        "isActive": bool(user.is_active),
        "emailVerified": bool(user.email_verified),
        "dateJoined": user.date_joined.isoformat() if user.date_joined else None,
        "lastLogin": user.last_login.isoformat() if user.last_login else None,
        "orderCount": len(orders),
        "paidCount": paid_count,
        "pendingCount": pending_count,
        "confirmedCount": confirmed_count,
        "rejectedCount": rejected_count,
        "totalSpent": total_spent,
        "totalPcs": total_pcs,
        "lastOrderAt": latest.created_at.isoformat() if latest else None,
        "latestPhone": latest.telepon if latest else "",
        "latestSchool": latest.sekolah if latest else "",
        "latestAddress": latest.alamat if latest else "",
        "recentOrders": [
            {
                "id": o.id,
                "code": o.code,
                "status": o.status,
                "statusLabel": o.get_status_display(),
                "total": o.total,
                "ongkir": o.ongkir,
                "createdAt": o.created_at.isoformat(),
                "itemCount": sum(it.qty for it in o.items.all()),
            }
            for o in orders[:10]
        ],
    }


def _is_admin(request: HttpRequest) -> bool:
    return request.user.is_authenticated and request.user.is_admin()


@ensure_csrf_cookie
def csrf_token_view(request: HttpRequest):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    return JsonResponse({"ok": True})


def auth_config(request: HttpRequest):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    return JsonResponse(
        {
            "googleClientId": getattr(settings, "GOOGLE_CLIENT_ID", ""),
            "emailVerificationRequired": is_email_verification_required(),
        }
    )


def register(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    throttle_key = f"register:{client_ip(request)}"
    if is_throttled(throttle_key, REGISTER_LIMIT, REGISTER_WINDOW):
        return JsonResponse(
            {"error": "Terlalu banyak pendaftaran dari jaringan ini. Coba lagi nanti."},
            status=429,
        )
    record_attempt(throttle_key)

    data = _json_body(request)
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    name = (data.get("name") or "").strip()

    try:
        validate_email(email)
    except ValidationError:
        return JsonResponse({"error": "Email tidak valid."}, status=400)
    try:
        validate_password(password)
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)

    require_verify = is_email_verification_required()
    existing = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).first()
    first, last = _split_name(name, email.split("@")[0])

    if existing is None:
        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    username=email,
                    email=email,
                    password=password,
                    first_name=first,
                    last_name=last,
                    role=User.Role.CUSTOMER,
                    email_verified=not require_verify,
                )
                if require_verify:
                    issue_and_send_otp(user)
        except Exception:
            logger.exception("Failed sending verification email during registration")
            return JsonResponse(
                {"error": "Gagal mengirim email verifikasi. Coba lagi beberapa saat."},
                status=503,
            )
    elif require_verify and not existing.email_verified and existing.is_active and not existing.is_admin():
        # Unverified customer restarting registration: refresh credentials & resend OTP if off cooldown.
        existing.first_name = first
        existing.last_name = last
        existing.set_password(password)
        existing.save(update_fields=["first_name", "last_name", "password"])
        if cooldown_remaining_seconds(existing) == 0:
            try:
                issue_and_send_otp(existing)
            except Exception:
                logger.exception("Failed resending verification email on re-register")
                return JsonResponse(
                    {"error": "Gagal mengirim email verifikasi. Coba lagi beberapa saat."},
                    status=503,
                )
    # Anti-enumeration: identical response whether or not a verified e-mail already exists.
    if require_verify:
        return JsonResponse(
            {
                "requiresVerification": True,
                "email": email,
                "expiresInMinutes": OTP_EXPIRY_MINUTES,
                "cooldownSeconds": OTP_RESEND_COOLDOWN_SECONDS,
                "message": "Kode verifikasi 6 digit telah dikirim ke email Anda. Cek kotak masuk atau folder Spam.",
            },
            status=200,
        )
    return JsonResponse(
        {
            "requiresVerification": False,
            "message": "Pendaftaran diterima. Silakan login dengan email dan password Anda.",
        },
        status=200,
    )


def verify_email_view(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = _json_body(request)
    email = (data.get("email") or "").strip().lower()
    raw_code = re.sub(r"\D", "", str(data.get("code") or ""))

    try:
        validate_email(email)
    except ValidationError:
        return JsonResponse({"error": "Email tidak valid."}, status=400)
    if len(raw_code) != 6:
        return JsonResponse({"error": "Masukkan kode verifikasi 6 digit."}, status=400)

    ip_key = f"verify-ip:{client_ip(request)}"
    email_key = f"verify-email:{email}"
    if is_throttled(email_key, VERIFY_OTP_LIMIT, VERIFY_OTP_WINDOW) or is_throttled(
        ip_key, VERIFY_OTP_LIMIT * 2, VERIFY_OTP_WINDOW
    ):
        return JsonResponse(
            {"error": "Terlalu banyak percobaan verifikasi. Coba lagi dalam beberapa menit."},
            status=429,
        )

    user = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).first()
    if user is None or not user.is_active or user.email_verified:
        record_attempt(email_key)
        record_attempt(ip_key)
        return JsonResponse(
            {"error": "Kode verifikasi tidak valid atau sudah kedaluwarsa."},
            status=400,
        )

    now = timezone.now()
    otp = (
        EmailVerificationCode.objects.filter(user=user, consumed_at__isnull=True)
        .order_by("-created_at")
        .first()
    )
    if otp is None or otp.expires_at <= now or otp.attempts >= OTP_MAX_ATTEMPTS:
        record_attempt(email_key)
        return JsonResponse(
            {"error": "Kode verifikasi sudah kedaluwarsa. Silakan kirim ulang kode baru."},
            status=400,
        )

    if not verify_otp_hash(user.id, raw_code, otp.code_hash):
        EmailVerificationCode.objects.filter(pk=otp.pk).update(attempts=F("attempts") + 1)
        otp.refresh_from_db(fields=["attempts"])
        record_attempt(email_key)
        record_attempt(ip_key)
        remaining = max(0, OTP_MAX_ATTEMPTS - otp.attempts)
        if remaining == 0:
            otp.consumed_at = now
            otp.save(update_fields=["consumed_at"])
            return JsonResponse(
                {"error": "Batas percobaan kode habis. Silakan kirim ulang kode baru."},
                status=400,
            )
        return JsonResponse(
            {"error": f"Kode verifikasi salah. Sisa percobaan: {remaining}."},
            status=400,
        )

    with transaction.atomic():
        otp.consumed_at = now
        otp.save(update_fields=["consumed_at"])
        EmailVerificationCode.objects.filter(
            user=user, consumed_at__isnull=True
        ).update(consumed_at=now)
        user.email_verified = True
        user.save(update_fields=["email_verified"])

    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return JsonResponse(
        {
            "user": _user_payload(user),
            "message": "Email berhasil diverifikasi.",
        }
    )


def resend_verification_view(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = _json_body(request)
    email = (data.get("email") or "").strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        return JsonResponse({"error": "Email tidak valid."}, status=400)

    ip_key = f"resend-ip:{client_ip(request)}"
    email_key = f"resend-email:{email}"
    if is_throttled(email_key, RESEND_OTP_LIMIT, RESEND_OTP_WINDOW) or is_throttled(
        ip_key, RESEND_OTP_IP_LIMIT, RESEND_OTP_IP_WINDOW
    ):
        return JsonResponse(
            {"error": "Terlalu banyak permintaan kirim ulang. Coba lagi nanti."},
            status=429,
        )

    user = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).first()
    if user is not None and user.is_active and not user.email_verified:
        remaining = cooldown_remaining_seconds(user)
        if remaining > 0:
            return JsonResponse(
                {
                    "error": f"Tunggu {remaining} detik sebelum mengirim ulang kode.",
                    "retryAfter": remaining,
                },
                status=429,
            )
        record_attempt(email_key)
        record_attempt(ip_key)
        try:
            issue_and_send_otp(user)
        except Exception:
            logger.exception("Failed resending verification OTP")
            return JsonResponse(
                {"error": "Gagal mengirim email verifikasi. Coba lagi beberapa saat."},
                status=503,
            )
    else:
        record_attempt(ip_key)

    return JsonResponse(
        {
            "ok": True,
            "cooldownSeconds": OTP_RESEND_COOLDOWN_SECONDS,
            "message": "Jika email terdaftar dan belum terverifikasi, kode baru telah dikirim.",
        }
    )


def login_view(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = _json_body(request)
    identifier = (data.get("email") or data.get("username") or "").strip().lower()
    password = data.get("password") or ""

    throttle_key = f"login:{identifier}" if identifier else f"login-ip:{client_ip(request)}"
    if is_throttled(throttle_key, LOGIN_LIMIT, LOGIN_WINDOW):
        return JsonResponse(
            {"error": "Terlalu banyak percobaan login. Coba lagi dalam beberapa menit."},
            status=429,
        )

    user = authenticate(username=identifier, password=password) if identifier else None
    if user is None:
        record_attempt(throttle_key)
        return JsonResponse({"error": "Email atau password salah."}, status=401)

    if not user.email_verified and not user.is_admin():
        remaining = cooldown_remaining_seconds(user)
        if remaining == 0:
            try:
                issue_and_send_otp(user)
                remaining = OTP_RESEND_COOLDOWN_SECONDS
            except Exception:
                logger.exception("Failed auto-sending OTP during unverified login attempt")
        return JsonResponse(
            {
                "error": "Email Anda belum diverifikasi. Masukkan kode 6 digit yang dikirim ke email Anda.",
                "code": "EMAIL_NOT_VERIFIED",
                "email": user.email or user.username,
                "cooldownSeconds": remaining,
            },
            status=403,
        )

    login(request, user)
    return JsonResponse({"user": _user_payload(user)})


def google_login_view(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    client_id = getattr(settings, "GOOGLE_CLIENT_ID", "").strip()
    if not client_id:
        return JsonResponse(
            {"error": "Login Google belum dikonfigurasi oleh admin."},
            status=503,
        )

    throttle_key = f"google-login-ip:{client_ip(request)}"
    if is_throttled(throttle_key, LOGIN_LIMIT * 3, LOGIN_WINDOW):
        return JsonResponse(
            {"error": "Terlalu banyak percobaan login. Coba lagi dalam beberapa menit."},
            status=429,
        )

    data = _json_body(request)
    credential = str(data.get("credential") or "").strip()
    if not credential:
        return JsonResponse({"error": "Token Google tidak ditemukan."}, status=400)

    try:
        idinfo = id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            client_id,
        )
    except Exception:
        record_attempt(throttle_key)
        return JsonResponse(
            {"error": "Token Google tidak valid atau kedaluwarsa. Coba lagi."},
            status=401,
        )

    email = str(idinfo.get("email") or "").strip().lower()
    if not email or not idinfo.get("email_verified"):
        return JsonResponse(
            {"error": "Email Google Anda belum terverifikasi."},
            status=400,
        )

    given = str(idinfo.get("given_name") or "").strip()
    family = str(idinfo.get("family_name") or "").strip()
    full_name = str(idinfo.get("name") or "").strip()
    if not given and full_name:
        given, family = _split_name(full_name, email.split("@")[0])
    elif not given:
        given = email.split("@")[0]

    user = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).first()
    if user is not None:
        if not user.is_active:
            return JsonResponse(
                {"error": "Akun Anda dinonaktifkan. Hubungi admin toko."},
                status=403,
            )
        update_fields: list[str] = []
        if not user.first_name and given:
            user.first_name = given[:150]
            user.last_name = family[:150]
            update_fields.extend(["first_name", "last_name"])
        if not user.email_verified:
            user.email_verified = True
            update_fields.append("email_verified")
            EmailVerificationCode.objects.filter(
                user=user, consumed_at__isnull=True
            ).update(consumed_at=timezone.now())
        if update_fields:
            user.save(update_fields=update_fields)
    else:
        user = User(
            username=email,
            email=email,
            first_name=given[:150],
            last_name=family[:150],
            role=User.Role.CUSTOMER,
            email_verified=True,
        )
        user.set_unusable_password()
        user.save()

    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return JsonResponse({"user": _user_payload(user)})


def logout_view(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    auth_logout(request)
    return JsonResponse({"ok": True})


@ensure_csrf_cookie
def me(request: HttpRequest):
    if request.method == "GET":
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Not authenticated"}, status=401)
        return JsonResponse({"user": _user_payload(request.user)})

    if request.method == "PATCH":
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Not authenticated"}, status=401)
        data = _json_body(request)
        name = str(data.get("name") or "").strip()
        if not name:
            return JsonResponse({"error": "Nama lengkap wajib diisi."}, status=400)
        first, last = _split_name(name, request.user.username)
        request.user.first_name = first
        request.user.last_name = last
        request.user.save(update_fields=["first_name", "last_name"])
        return JsonResponse({"user": _user_payload(request.user)})

    return JsonResponse({"error": "Method not allowed"}, status=405)


def change_password(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Login diperlukan."}, status=401)

    data = _json_body(request)
    current = str(data.get("currentPassword") or "")
    new_pw = str(data.get("newPassword") or "")

    if not current or not request.user.check_password(current):
        return JsonResponse({"error": "Password saat ini tidak sesuai."}, status=400)
    if not new_pw:
        return JsonResponse({"error": "Password baru wajib diisi."}, status=400)

    try:
        validate_password(new_pw, user=request.user)
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)

    request.user.set_password(new_pw)
    request.user.save(update_fields=["password"])
    update_session_auth_hash(request, request.user)
    return JsonResponse({"ok": True, "message": "Password berhasil diperbarui."})


# --------------------------------------------------------------------------- admin customers


def admin_customers_list(request: HttpRequest):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    if not _is_admin(request):
        return JsonResponse({"error": "Hanya admin."}, status=403)

    order_prefetch = Prefetch(
        "orders",
        queryset=Order.objects.prefetch_related("items").order_by("-created_at"),
    )
    users = list(User.objects.all().prefetch_related(order_prefetch).order_by("-date_joined"))
    return JsonResponse(
        {
            "count": len(users),
            "customers": [_customer_payload(u) for u in users],
        }
    )


def admin_customer_update(request: HttpRequest, user_id: int):
    if request.method != "PATCH":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    if not _is_admin(request):
        return JsonResponse({"error": "Hanya admin."}, status=403)

    order_prefetch = Prefetch(
        "orders",
        queryset=Order.objects.prefetch_related("items").order_by("-created_at"),
    )
    target = User.objects.prefetch_related(order_prefetch).filter(id=user_id).first()
    if not target:
        return JsonResponse({"error": "Pengguna tidak ditemukan."}, status=404)

    data = _json_body(request)
    update_fields: list[str] = []

    if "name" in data:
        name = str(data.get("name") or "").strip()
        if not name:
            return JsonResponse({"error": "Nama pengguna tidak boleh kosong."}, status=400)
        first, last = _split_name(name, target.username)
        target.first_name = first
        target.last_name = last
        update_fields.extend(["first_name", "last_name"])

    if "isActive" in data:
        desired_active = bool(data.get("isActive"))
        if target.id == request.user.id and not desired_active:
            return JsonResponse(
                {"error": "Anda tidak dapat menonaktifkan akun Anda sendiri."},
                status=400,
            )
        if not desired_active and target.is_admin():
            other_admins = User.objects.filter(
                Q(role=User.Role.ADMIN) | Q(is_superuser=True),
                is_active=True,
            ).exclude(id=target.id)
            if not other_admins.exists():
                return JsonResponse(
                    {"error": "Minimal harus ada satu akun admin yang aktif."},
                    status=400,
                )
        target.is_active = desired_active
        update_fields.append("is_active")

    if "role" in data:
        new_role = str(data.get("role") or "").strip().lower()
        valid_roles = [r.value for r in User.Role]
        if new_role not in valid_roles:
            return JsonResponse({"error": "Peran tidak valid."}, status=400)
        if target.id == request.user.id and new_role != User.Role.ADMIN:
            return JsonResponse(
                {"error": "Anda tidak dapat menurunkan peran admin Anda sendiri."},
                status=400,
            )
        if target.is_superuser and new_role != User.Role.ADMIN:
            return JsonResponse(
                {"error": "Peran superuser tidak dapat diturunkan lewat panel ini."},
                status=400,
            )
        if new_role != User.Role.ADMIN and target.is_admin():
            other_admins = User.objects.filter(
                Q(role=User.Role.ADMIN) | Q(is_superuser=True),
                is_active=True,
            ).exclude(id=target.id)
            if not other_admins.exists():
                return JsonResponse(
                    {"error": "Minimal harus ada satu akun admin yang aktif."},
                    status=400,
                )
        target.role = new_role
        update_fields.append("role")

    if update_fields:
        target.save(update_fields=list(dict.fromkeys(update_fields)))

    return JsonResponse({"customer": _customer_payload(target)})


# --------------------------------------------------------------------------- store settings


def store_settings_public(request: HttpRequest):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    settings_obj = StoreSettings.get_solo()
    return JsonResponse({"settings": _store_settings_payload(settings_obj)})


def admin_store_settings(request: HttpRequest):
    if not _is_admin(request):
        return JsonResponse({"error": "Hanya admin."}, status=403)

    settings_obj = StoreSettings.get_solo()

    if request.method == "GET":
        return JsonResponse({"settings": _store_settings_payload(settings_obj)})

    if request.method != "PATCH":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = _json_body(request)

    if "name" in data:
        val = str(data.get("name") or "").strip()
        if not val:
            return JsonResponse({"error": "Nama toko wajib diisi."}, status=400)
        settings_obj.name = val[:120]

    if "tagline" in data:
        settings_obj.tagline = str(data.get("tagline") or "").strip()[:160]

    if "whatsapp" in data:
        raw_wa = re.sub(r"\D", "", str(data.get("whatsapp") or ""))
        if not raw_wa:
            return JsonResponse({"error": "Nomor WhatsApp wajib diisi."}, status=400)
        if raw_wa.startswith("0"):
            raw_wa = "62" + raw_wa[1:]
        elif not raw_wa.startswith("62"):
            raw_wa = "62" + raw_wa
        settings_obj.whatsapp = raw_wa[:32]
        if "whatsappDisplay" not in data:
            settings_obj.whatsapp_display = ("0" + raw_wa[2:])[:32]

    if "whatsappDisplay" in data:
        disp = str(data.get("whatsappDisplay") or "").strip()
        if disp:
            settings_obj.whatsapp_display = disp[:32]

    if "email" in data:
        em = str(data.get("email") or "").strip()
        try:
            validate_email(em)
        except ValidationError:
            return JsonResponse({"error": "Format email toko tidak valid."}, status=400)
        settings_obj.email = em[:160]

    if "address" in data:
        addr = str(data.get("address") or "").strip()
        if not addr:
            return JsonResponse({"error": "Alamat toko wajib diisi."}, status=400)
        settings_obj.address = addr

    if "hours" in data:
        settings_obj.hours = str(data.get("hours") or "").strip()[:160]

    if "freeShippingMinQty" in data:
        try:
            qty = int(data.get("freeShippingMinQty"))
        except (TypeError, ValueError):
            return JsonResponse({"error": "Minimal qty gratis ongkir harus berupa angka."}, status=400)
        if qty < 0 or qty > 10000:
            return JsonResponse({"error": "Minimal qty harus antara 0 sampai 10.000."}, status=400)
        settings_obj.free_shipping_min_qty = qty

    if "bankInfo" in data:
        settings_obj.bank_info = str(data.get("bankInfo") or "").strip()

    socials = data.get("socials")
    if isinstance(socials, dict):
        url_validator = URLValidator(schemes=["http", "https"])
        for field in ("instagram", "facebook", "tiktok"):
            if field in socials:
                raw_url = str(socials.get(field) or "").strip()
                if raw_url:
                    try:
                        url_validator(raw_url)
                    except ValidationError:
                        return JsonResponse(
                            {"error": f"URL {field.title()} harus diawali http:// atau https://."},
                            status=400,
                        )
                setattr(settings_obj, field, raw_url[:240])

    settings_obj.save()
    return JsonResponse({"settings": _store_settings_payload(settings_obj)})


# --------------------------------------------------------------------------- saved shipping addresses

MAX_SAVED_ADDRESSES = 20


def addresses_collection(request: HttpRequest):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Login diperlukan."}, status=401)

    if request.method == "GET":
        addresses = _user_addresses_payload(request.user)
        fallback = None
        if not addresses:
            latest = (
                Order.objects.filter(user=request.user)
                .order_by("-created_at")
                .first()
            )
            if latest and (latest.nama or latest.telepon or latest.alamat):
                fallback = {
                    "nama": latest.nama,
                    "telepon": latest.telepon,
                    "sekolah": latest.sekolah,
                    "alamat": latest.alamat,
                }
        return JsonResponse(
            {
                "addresses": addresses,
                "fallbackFromOrder": fallback,
            }
        )

    if request.method == "POST":
        existing_count = ShippingAddress.objects.filter(user=request.user).count()
        if existing_count >= MAX_SAVED_ADDRESSES:
            return JsonResponse(
                {"error": f"Maksimal {MAX_SAVED_ADDRESSES} alamat tersimpan per akun."},
                status=400,
            )

        data = _json_body(request)
        label = (str(data.get("label") or "").strip() or "Rumah")[:40]
        nama = str(data.get("nama") or "").strip()[:120]
        telepon = str(data.get("telepon") or "").strip()[:32]
        sekolah = str(data.get("sekolah") or "").strip()[:160]
        alamat = str(data.get("alamat") or "").strip()

        if not (nama and telepon and alamat):
            return JsonResponse(
                {"error": "Nama penerima, nomor HP, dan alamat wajib diisi."},
                status=400,
            )

        want_default = bool(data.get("isDefault")) or existing_count == 0

        with transaction.atomic():
            if want_default:
                ShippingAddress.objects.filter(user=request.user, is_default=True).update(
                    is_default=False
                )
            addr = ShippingAddress.objects.create(
                user=request.user,
                label=label,
                nama=nama,
                telepon=telepon,
                sekolah=sekolah,
                alamat=alamat,
                is_default=want_default,
            )

        return JsonResponse(
            {
                "address": _address_payload(addr),
                "addresses": _user_addresses_payload(request.user),
            },
            status=201,
        )

    return JsonResponse({"error": "Method not allowed"}, status=405)


def address_detail(request: HttpRequest, address_id: int):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Login diperlukan."}, status=401)

    addr = ShippingAddress.objects.filter(id=address_id, user=request.user).first()
    if not addr:
        return JsonResponse({"error": "Alamat tidak ditemukan."}, status=404)

    if request.method == "PATCH":
        data = _json_body(request)

        if "label" in data:
            addr.label = (str(data.get("label") or "").strip() or "Rumah")[:40]
        if "nama" in data:
            nama = str(data.get("nama") or "").strip()[:120]
            if not nama:
                return JsonResponse({"error": "Nama penerima wajib diisi."}, status=400)
            addr.nama = nama
        if "telepon" in data:
            telepon = str(data.get("telepon") or "").strip()[:32]
            if not telepon:
                return JsonResponse({"error": "Nomor HP wajib diisi."}, status=400)
            addr.telepon = telepon
        if "sekolah" in data:
            addr.sekolah = str(data.get("sekolah") or "").strip()[:160]
        if "alamat" in data:
            alamat = str(data.get("alamat") or "").strip()
            if not alamat:
                return JsonResponse({"error": "Alamat pengiriman wajib diisi."}, status=400)
            addr.alamat = alamat

        with transaction.atomic():
            if "isDefault" in data:
                want_default = bool(data.get("isDefault"))
                if want_default:
                    ShippingAddress.objects.filter(user=request.user, is_default=True).exclude(
                        id=addr.id
                    ).update(is_default=False)
                    addr.is_default = True
                else:
                    other = (
                        ShippingAddress.objects.filter(user=request.user)
                        .exclude(id=addr.id)
                        .order_by("-updated_at")
                        .first()
                    )
                    if other is not None:
                        addr.is_default = False
                        if not ShippingAddress.objects.filter(
                            user=request.user, is_default=True
                        ).exclude(id=addr.id).exists():
                            other.is_default = True
                            other.save(update_fields=["is_default"])
                    else:
                        addr.is_default = True
            addr.save()

        return JsonResponse(
            {
                "address": _address_payload(addr),
                "addresses": _user_addresses_payload(request.user),
            }
        )

    if request.method == "DELETE":
        was_default = bool(addr.is_default)
        with transaction.atomic():
            addr.delete()
            if was_default:
                replacement = (
                    ShippingAddress.objects.filter(user=request.user)
                    .order_by("-updated_at")
                    .first()
                )
                if replacement is not None:
                    replacement.is_default = True
                    replacement.save(update_fields=["is_default"])
        return JsonResponse(
            {
                "ok": True,
                "addresses": _user_addresses_payload(request.user),
            }
        )

    return JsonResponse({"error": "Method not allowed"}, status=405)
