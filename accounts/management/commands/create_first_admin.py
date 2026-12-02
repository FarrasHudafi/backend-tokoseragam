from django.core.management.base import BaseCommand

from accounts.models import ApiToken, User


class Command(BaseCommand):
    help = "Create (or promote) the first top-level admin account and print its bearer token."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--name", default="Admin")
        parser.add_argument("--password", required=True)

    def handle(self, *args, **opts):
        email = opts["email"].strip().lower()
        user, created = User.objects.update_or_create(
            username=email,
            defaults={
                "email": email,
                "first_name": opts["name"],
                "role": User.Role.ADMIN,
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created:
            user.set_password(opts["password"])
            user.save(update_fields=["password"])

        token = ApiToken.issue(user)
        self.stdout.write(self.style.SUCCESS(f"{'Created' if created else 'Updated'} admin '{email}'"))
        self.stdout.write(f"  Login: http://localhost:8000/admin/")
        self.stdout.write(f"  Bearer token: {token}")
