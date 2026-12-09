from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path


def health(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health", health, name="api_health"),
    # Alias tanpa prefix api/ untuk health-checker eksternal (mis. probe port lokal).
    path("health", health, name="health"),
    path("api/auth/", include("accounts.urls")),
    # Order endpoints (create/detail/my list) AND the invoice PDF route live in orders/urls.py.
    path("api/orders/", include("orders.urls")),
]
