from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser

User = get_user_model()


class TokenAuthMiddleware:
    """Populate ``request.user`` from an ``Authorization: Bearer <token>`` header.

    Runs after ``AuthenticationMiddleware`` so a session user (e.g. the built-in
    Django admin) is respected first; the token path only fills in when there is no
    authenticated session user yet.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.user.is_authenticated:
            header = request.META.get("HTTP_AUTHORIZATION", "")
            token = None
            if header.startswith("Bearer "):
                token = header[7:].strip()
            elif request.GET.get("token"):  # allow plain links (e.g. /invoice.pdf?token=...)
                token = str(request.GET["token"]).strip()

            if token:
                try:
                    request.user = User.objects.get(api_token__token=token)
                except User.DoesNotExist:
                    request.user = AnonymousUser()
        return self.get_response(request)
