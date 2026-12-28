from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.http import JsonResponse
from django.urls import include, path


def health(request):
    return JsonResponse({"status": "ok"})


def index(request):
    return JsonResponse({"service": "Seragam Buah Hati API", "status": "ok"})


urlpatterns = [
    path("", index, name="index"),
    path("admin/", admin.site.urls),
    path("api/health", health, name="api_health"),
    # Alias tanpa prefix api/ untuk health-checker eksternal (mis. probe port lokal).
    path("health", health, name="health"),
    path("api/auth/", include("accounts.urls")),
    # Order endpoints (create/detail/my list) AND the invoice PDF route live in orders/urls.py.
    path("api/orders/", include("orders.urls")),
    # Product catalog (public storefront API + admin CRUD) lives in products/urls.py.
    path("api/", include("products.urls")),
]

# Serve uploaded media directly in development (product images). In production
# the storefront uses the /api/products/images/<id>/ endpoint instead.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
