from datetime import date
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from machine.models import IdentityRecord, IdentityAttribute
from machine.services import audit

class Command(BaseCommand):
    help = "Create fictional synthetic records for Project MACHINE demos."

    def handle(self, *args, **options):
        # Names and references are fictional test data. Do not add real personal data.
        rows = [
            ("SYN-1001", "Amani", "Kito", date(1990, 4, 12), "REG-DEMO-001"),
            ("SYN-1002", "Nia", "Baraka", date(1987, 8, 3), "REG-DEMO-002"),
            ("SYN-1003", "Amani", "Kito", date(1990, 4, 12), "REG-DEMO-001"),
            ("SYN-1004", "Zuri", "Malaika", date(1995, 11, 21), "REG-DEMO-004"),
        ]
        created = 0
        for ref, given, family, dob, demo_reg in rows:
            identity, was_created = IdentityRecord.objects.get_or_create(
                reference_code=ref,
                defaults={
                    "given_name": given,
                    "family_name": family,
                    "date_of_birth": dob,
                    "source_code": "SYNTHETIC_DEMO",
                },
            )
            if was_created:
                created += 1
            IdentityAttribute.objects.get_or_create(
                identity=identity,
                attribute_type="demo_registration",
                normalized_value=demo_reg,
                defaults={"source_code": "SYNTHETIC_DEMO"},
            )
        self.stdout.write(self.style.SUCCESS(f"Seeded demo data. New identities: {created}."))
        self.stdout.write("All records are fictional and intended for testing only.")
