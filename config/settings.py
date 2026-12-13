"""Django settings for the Toko Seragam (Buah Hati) backend."""
import os
from pathlib import Path
from urllib.parse import urlparse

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
    ALLOWED_HOSTS = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]


def _db_from_url(url: str) -> dict:
    """Parse a postgres:// connection string into Django DATABASES config."""
    p = urlparse(url)
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": (p.path or "/toko_seragam").lstrip("/"),
        "USER": p.username or "",
        "PASSWORD": p.password or "",
        "HOST": p.hostname or "localhost",
        "PORT": str(p.port or 5432),
    }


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

# Transport security — only enforced in production (DEBUG=False).
if not DEBUG:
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
    CORS_ALLOWED_ORIGINS = _cors_origins
    CSRF_TRUSTED_ORIGINS = list(dict.fromkeys(_cors_origins + _extra_trusted_origins))
