import json

from django.contrib.auth import authenticate, login, logout as auth_logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie

from .models import User
from .throttling import (
    LOGIN_LIMIT,
    LOGIN_WINDOW,
    REGISTER_LIMIT,
    REGISTER_WINDOW,
    client_ip,
    is_throttled,
    record_attempt,
)


def _json_body(request: HttpRequest) -> dict:
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return {}


def _user_payload(user: User) -> dict:
    full = f"{user.first_name} {user.last_name}".strip()
    return {
        "id": user.id,
        "email": user.email or "",
        "name": full or user.username,
        "role": user.role,
        "isAdmin": user.is_admin(),
    }


@ensure_csrf_cookie
def csrf_token_view(request: HttpRequest):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    return JsonResponse({"ok": True})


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

    if not email or "@" not in email:
        return JsonResponse({"error": "Email tidak valid."}, status=400)
    try:
        validate_password(password)
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=400)
    # Anti-enumeration: the response must be identical whether or not the e-mail
    # is already registered — including NOT starting a session here, because a
    # Set-Cookie header on success would reveal which e-mails have an account.
    # New users log in manually right after registering.
    if not User.objects.filter(Q(email=email) | Q(username=email)).exists():
        parts = [p for p in name.split() if p]
        first = parts[0] if parts else email.split("@")[0]
        last = " ".join(parts[1:]) if len(parts) > 1 else ""
        # `username` is set to the e-mail; model.save() does not run form validators, so this is fine.
        User.objects.create_user(
            username=email, email=email, password=password, first_name=first, last_name=last,
            role=User.Role.CUSTOMER,
        )
    return JsonResponse(
        {"message": "Pendaftaran diterima. Silakan login dengan email dan password Anda."},
        status=200,
    )


def login_view(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = _json_body(request)
    identifier = (data.get("email") or data.get("username") or "").strip().lower()
    password = data.get("password") or ""

    # Keyed on the account identifier so brute-forcing one account is blocked
    # even when the attacker rotates IPs; empty identifier falls back to IP.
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

    login(request, user)
    return JsonResponse({"user": _user_payload(user)})


def logout_view(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    auth_logout(request)
    return JsonResponse({"ok": True})


@ensure_csrf_cookie
def me(request: HttpRequest):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Not authenticated"}, status=401)
    return JsonResponse({"user": _user_payload(request.user)})
