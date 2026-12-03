import json

from django.contrib.auth import authenticate, login, logout as auth_logout
from django.db.models import Q
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie

from .models import User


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

    data = _json_body(request)
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    name = (data.get("name") or "").strip()

    if not email or "@" not in email:
        return JsonResponse({"error": "Email tidak valid."}, status=400)
    if len(password) < 6:
        return JsonResponse({"error": "Password minimal 6 karakter."}, status=400)
    if User.objects.filter(Q(email=email) | Q(username=email)).exists():
        return JsonResponse({"error": "Email sudah terdaftar. Silakan login."}, status=409)

    parts = [p for p in name.split() if p]
    first = parts[0] if parts else email.split("@")[0]
    last = " ".join(parts[1:]) if len(parts) > 1 else ""

    # `username` is set to the e-mail; model.save() does not run form validators, so this is fine.
    user = User.objects.create_user(
        username=email, email=email, password=password, first_name=first, last_name=last,
        role=User.Role.CUSTOMER,
    )
    login(request, user)
    return JsonResponse({"user": _user_payload(user)}, status=201)


def login_view(request: HttpRequest):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = _json_body(request)
    identifier = (data.get("email") or data.get("username") or "").strip().lower()
    password = data.get("password") or ""

    user = authenticate(username=identifier, password=password) if identifier else None
    if user is None:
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
