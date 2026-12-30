"""Cryptographic 6-digit email OTP issuance, verification, and Gmail-friendly HTML mail."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.utils import timezone
from django.utils.html import escape

from .models import EmailVerificationCode, StoreSettings, User

OTP_EXPIRY_MINUTES = 15
OTP_RESEND_COOLDOWN_SECONDS = 60
OTP_MAX_ATTEMPTS = 5


def is_email_verification_required() -> bool:
    return bool(getattr(settings, "EMAIL_VERIFICATION_REQUIRED", False))


def hash_otp(user_id: int, code: str) -> str:
    """Derive a keyed SHA-256 digest so raw OTP codes are never stored in Postgres."""
    secret = str(settings.SECRET_KEY).encode("utf-8")
    msg = f"email-otp:{user_id}:{code}".encode("utf-8")
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()


def verify_otp_hash(user_id: int, code: str, stored_hash: str) -> bool:
    expected = hash_otp(user_id, code)
    return hmac.compare_digest(expected, stored_hash)


def cooldown_remaining_seconds(user: User) -> int:
    latest = (
        EmailVerificationCode.objects.filter(user=user)
        .order_by("-created_at")
        .first()
    )
    if not latest:
        return 0
    elapsed = (timezone.now() - latest.created_at).total_seconds()
    remaining = int(OTP_RESEND_COOLDOWN_SECONDS - elapsed)
    return max(0, remaining)


def issue_and_send_otp(user: User) -> EmailVerificationCode:
    """Create a fresh single-use 6-digit OTP, invalidate prior codes, and send email."""
    now = timezone.now()
    raw_code = f"{secrets.randbelow(1_000_000):06d}"
    spaced_code = f"{raw_code[:3]} {raw_code[3:]}"

    EmailVerificationCode.objects.filter(
        user=user,
        consumed_at__isnull=True,
    ).update(consumed_at=now)

    otp = EmailVerificationCode.objects.create(
        user=user,
        code_hash=hash_otp(user.id, raw_code),
        expires_at=now + timedelta(minutes=OTP_EXPIRY_MINUTES),
    )

    store = StoreSettings.get_solo()
    store_name = store.name or "Seragam Buah Hati"
    recipient_name = (f"{user.first_name} {user.last_name}".strip()) or user.email.split("@")[0]

    subject = f"{raw_code} — Kode Verifikasi Email {store_name}"

    text_body = (
        f"Halo {recipient_name},\n\n"
        f"Terima kasih telah mendaftar di {store_name}.\n"
        f"Masukkan kode verifikasi 6 digit berikut untuk mengaktifkan akun Anda:\n\n"
        f"    {spaced_code}\n\n"
        f"Kode ini berlaku selama {OTP_EXPIRY_MINUTES} menit.\n"
        f"Demi keamanan, jangan bagikan kode ini kepada siapa pun.\n\n"
        f"Jika Anda tidak merasa mendaftar, abaikan email ini.\n\n"
        f"Salam,\n{store_name}"
    )

    safe_name = escape(recipient_name)
    safe_store = escape(store_name)
    safe_address = escape(store.address or "")

    html_body = f"""<!doctype html>
<html lang="id">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width,initial-scale=1" />
    <title>{escape(subject)}</title>
  </head>
  <body style="margin:0;padding:0;background-color:#f7f6f2;font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;color:#111827;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color:#f7f6f2;padding:32px 16px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;background-color:#ffffff;border:1px solid #e5e7eb;border-radius:20px;overflow:hidden;">
            <tr>
              <td style="padding:28px 32px 20px;border-bottom:1px solid #f3f4f6;">
                <div style="width:36px;height:4px;border-radius:999px;background-color:#ffcb00;margin-bottom:14px;"></div>
                <p style="margin:0;font-size:18px;font-weight:700;color:#000000;">{safe_store}</p>
              </td>
            </tr>
            <tr>
              <td style="padding:28px 32px;">
                <h1 style="margin:0 0 10px;font-size:22px;line-height:1.3;color:#000000;">Verifikasi email Anda</h1>
                <p style="margin:0 0 22px;font-size:14px;line-height:1.6;color:#4b5563;">
                  Halo <strong>{safe_name}</strong>, masukkan kode 6 digit di bawah ini pada halaman verifikasi untuk mengaktifkan akun Anda.
                </p>
                <div style="background-color:#f7f6f2;border:1px solid #e5e7eb;border-radius:14px;padding:20px;text-align:center;margin:0 0 22px;">
                  <div style="font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace;font-size:32px;font-weight:700;letter-spacing:0.22em;color:#000000;">
                    {spaced_code}
                  </div>
                  <p style="margin:10px 0 0;font-size:12px;color:#6b7280;">
                    Berlaku selama {OTP_EXPIRY_MINUTES} menit
                  </p>
                </div>
                <p style="margin:0;font-size:13px;line-height:1.6;color:#6b7280;">
                  Demi keamanan akun, jangan bagikan kode ini kepada siapa pun. Jika Anda tidak merasa mendaftar di {safe_store}, Anda dapat mengabaikan email ini.
                </p>
              </td>
            </tr>
            <tr>
              <td style="padding:18px 32px;background-color:#faf9f6;border-top:1px solid #f3f4f6;font-size:12px;color:#9ca3af;">
                {safe_store}{f" &middot; {safe_address}" if safe_address else ""}
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""

    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[user.email],
    )
    msg.attach_alternative(html_body, "text/html")
    msg.send(fail_silently=False)
    return otp
