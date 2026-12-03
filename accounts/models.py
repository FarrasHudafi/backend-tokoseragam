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
