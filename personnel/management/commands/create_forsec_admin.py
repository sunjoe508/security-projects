import secrets

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = "Create FOR-SEC's one administrator and print its initial password once."

    def add_arguments(self, parser):
        parser.add_argument("--username", default="admin")
        parser.add_argument("--email", default="admin@for-sec.local")

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        if User.objects.filter(is_superuser=True).exists():
            raise CommandError(
                "An administrator already exists. FOR-SEC allows only one."
            )
        username = options["username"].strip()
        if not username or User.objects.filter(username=username).exists():
            raise CommandError("Choose a unique, non-empty administrator username.")
        password = secrets.token_urlsafe(32)
        User.objects.create_superuser(
            username=username,
            email=options["email"].strip(),
            password=password,
        )
        self.stdout.write(self.style.SUCCESS("FOR-SEC administrator created."))
        self.stdout.write(f"Username: {username}")
        self.stdout.write(f"Initial password: {password}")
        self.stdout.write("Save this password now; it will not be shown again.")
