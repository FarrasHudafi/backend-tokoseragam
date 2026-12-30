"""Django settings for the Toko Seragam (Buah Hati) backend."""
import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load local .env (if present). Real deployments may provide these via the environment.
dotenv.load_dotenv(BASE_DIR / ".env")

# Fail-closed: tanpa SECRET_KEY eksplisit, server menolak jalan di mode
# non-debug daripada memakai kunci default yang sudah diketahui publik.
SECRET_KEY = os.environ.get("SECRET_KEY", "")
DEBUG = os.environ.get("DEBUG", "False").lower() in ("1", "true", "yes")

if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-insecure-secret-change-me"  # hanya untuk pengembangan lokal
    else:
        raise RuntimeError(
            "SECRET_KEY belum diset. Isi variabel SECRET_KEY di environment "
            "atau backend/.env sebelum menjalankan tanpa DEBUG."
        )

if DEBUG:
    ALLOWED_HOSTS = ["*"]
else:
    ALLOWED_HOSTS = [
        h.strip()
        for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
        if h.strip()
    ]
    _render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
    if _render_host and _render_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_render_host)
    if os.environ.get("VERCEL"):
        for _vh in (
            ".vercel.app",
            os.environ.get("VERCEL_URL", "").strip(),
            os.environ.get("VERCEL_PROJECT_PRODUCTION_URL", "").strip(),
        ):
            if _vh and _vh not in ALLOWED_HOSTS:
                ALLOWED_HOSTS.append(_vh)


def _db_from_url(url: str) -> dict:
    """Parse a postgres:// or postgresql:// URL (including Neon SSL params)."""
    p = urlparse(url)
    host = p.hostname or "localhost"
    qs = parse_qs(p.query)

    options: dict[str, str] = {}
    for key in ("sslmode", "channel_binding", "connect_timeout", "options"):
        vals = qs.get(key)
        if vals and vals[0]:
            options[key] = vals[0]

    # Remote Postgres providers (Neon, Supabase, Aiven, Render) require SSL.
    if host not in ("localhost", "127.0.0.1") and "sslmode" not in options:
        options["sslmode"] = "require"

    is_pooler = "-pooler" in host
    cfg: dict = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote((p.path or "/toko_seragam").lstrip("/")),
        "USER": unquote(p.username or ""),
        "PASSWORD": unquote(p.password or ""),
        "HOST": host,
        "PORT": str(p.port or 5432),
        # PgBouncer transaction poolers (Neon -pooler) work best with CONN_MAX_AGE=0.
        "CONN_MAX_AGE": 0 if is_pooler else 60,
        "CONN_HEALTH_CHECKS": True,
    }
    if options:
        cfg["OPTIONS"] = options
    return cfg


DATABASES = {
    "default": _db_from_url(
        os.environ.get("DATABASE_URL", "postgres://postgres:postgres@localhost:5432/toko_seragam")
    )
}

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third-party
    "corsheaders",
    # local apps
    "accounts",
    "orders",
    "invoices",
    "products",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "id-id"
TIME_ZONE = "Asia/Jakarta"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Media (user-uploaded product images). Files live on disk under MEDIA_ROOT;
# the database stores only the reference (see products.models.ProductImage).
# Storefront images are served through the /api/products/images/<id>/ endpoint
# so they flow via the same-origin Next.js proxy; MEDIA_URL is kept for direct
# access in development and for the Django admin preview.
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

_use_cloudinary = bool(
    os.environ.get("CLOUDINARY_URL", "").strip()
    or (
        os.environ.get("CLOUDINARY_CLOUD_NAME", "").strip()
        and os.environ.get("CLOUDINARY_API_KEY", "").strip()
        and os.environ.get("CLOUDINARY_API_SECRET", "").strip()
    )
)

STORAGES = {
    "default": {
        "BACKEND": (
            "config.storage.CloudinaryMediaStorage"
            if _use_cloudinary
            else "django.core.files.storage.FileSystemStorage"
        ),
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Session & CSRF cookies — HttpOnly session cookie authenticated through the same-origin
# Next.js proxy (or explicit CORS origins with credentials).
# Sliding session: jendela umur sesi dihitung dari terakhir kali user AKTIF, bukan
# dari waktu login. Tiap request yang sah memperpanjang umur sesi — cookie sesi dan
# baris django_session.expire_date dua-duanya di-refresh oleh Django.
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14  # anggur 14 hari -> logout
SESSION_SAVE_EVERY_REQUEST = True  # perpanjang jendela tiap request aktif
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG

CSRF_COOKIE_HTTPONLY = False  # frontend reads `csrftoken` cookie to attach `X-CSRFToken`
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = not DEBUG

# Google OAuth (Sign in with Google — Google Identity Services)
GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()

# Email / SMTP (Gmail App Password or any standard SMTP provider)
EMAIL_HOST = os.environ.get("EMAIL_HOST", "smtp.gmail.com").strip()
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587").strip() or "587")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "True").strip().lower() in ("1", "true", "yes")
EMAIL_USE_SSL = os.environ.get("EMAIL_USE_SSL", "False").strip().lower() in ("1", "true", "yes")
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "").strip()
# Gmail App Passwords are displayed in 4-char groups with spaces; strip spaces safely.
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "").replace(" ", "").strip()
EMAIL_TIMEOUT = int(os.environ.get("EMAIL_TIMEOUT", "10").strip() or "10")

_smtp_configured = bool(EMAIL_HOST_USER and EMAIL_HOST_PASSWORD)
EMAIL_BACKEND = (
    os.environ.get("EMAIL_BACKEND", "").strip()
    or (
        "django.core.mail.backends.smtp.EmailBackend"
        if _smtp_configured
        else "django.core.mail.backends.console.EmailBackend"
    )
)
DEFAULT_FROM_EMAIL = (
    os.environ.get("DEFAULT_FROM_EMAIL", "").strip()
    or (
        f"Seragam Buah Hati <{EMAIL_HOST_USER}>"
        if EMAIL_HOST_USER
        else "Seragam Buah Hati <no-reply@seragambuahhati.local>"
    )
)

_verify_env = os.environ.get("EMAIL_VERIFICATION_REQUIRED", "").strip().lower()
if _verify_env in ("1", "true", "yes"):
    EMAIL_VERIFICATION_REQUIRED = True
elif _verify_env in ("0", "false", "no"):
    EMAIL_VERIFICATION_REQUIRED = False
else:
    # Auto-enable whenever SMTP credentials are configured (or in local DEBUG console mode).
    EMAIL_VERIFICATION_REQUIRED = _smtp_configured or DEBUG

# Transport security — only enforced in production (DEBUG=False).
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31_536_000  # 1 year
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True

_cors_origins = [
    o.strip()
    for o in os.environ.get("CORS_ORIGIN", "http://localhost:3000").split(",")
    if o.strip()
]

# Extra trusted origins (mis. tunnel ngrok untuk demo) harus disebut eksplisit
# lewat environment — tidak ada pola wildcard.
_extra_trusted_origins = [
    o.strip()
    for o in os.environ.get("EXTRA_TRUSTED_ORIGINS", "").split(",")
    if o.strip()
]

CORS_ALLOW_CREDENTIALS = True
if DEBUG:
    CORS_ALLOWED_ORIGIN_REGEXES = [
        r"^https?://localhost(:\d+)?$",
        r"^https?://127\.0\.0\.1(:\d+)?$",
    ]
    CSRF_TRUSTED_ORIGINS = list(
        dict.fromkeys(
            _cors_origins
            + [
                "http://localhost:3000",
                "http://127.0.0.1:3000",
            ]
            + _extra_trusted_origins
        )
    )
else:
    _auto_origins = []
    for _host_env in ("RENDER_EXTERNAL_HOSTNAME", "VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
        _h = os.environ.get(_host_env, "").strip()
        if _h:
            _auto_origins.append(f"https://{_h}")
    CORS_ALLOWED_ORIGINS = _cors_origins
    CSRF_TRUSTED_ORIGINS = list(
        dict.fromkeys(_cors_origins + _extra_trusted_origins + _auto_origins)
    )
