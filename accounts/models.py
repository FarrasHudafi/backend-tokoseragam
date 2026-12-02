from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Shop user. Customers register themselves; admins are seeded from SQL."""

    class Role(models.TextChoices):
        CUSTOMER = "customer", "Customer"
        ADMIN = "admin", "Admin"

    role = models.CharField(max_length=16, choices=Role.choices, default=Role.CUSTOMER)

    def is_admin(self) -> bool:
        return self.role == self.Role.ADMIN or bool(self.is_superuser)


class ApiToken(models.Model):
    """Bearer token for the JSON API. Avoids cookie/CORS issues between Next.js and Django."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="api_token")
    token = models.CharField(max_length=64, unique=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @classmethod
    def issue(cls, user: "User") -> str:
        obj, _created = cls.objects.get_or_create(user=user)
        if not obj.token:
            import secrets

            obj.token = secrets.token_urlsafe(32)
            obj.save(update_fields=["token"])
        return obj.token

    def __str__(self):  # pragma: no cover - display helper
        return f"{self.user_id}:{self.token[:6]}…"
