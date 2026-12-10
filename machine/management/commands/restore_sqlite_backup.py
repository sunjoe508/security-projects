from getpass import getuser
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from machine.backups import _readonly_connection, restore_sqlite_file


class Command(BaseCommand):
    help = "Restore a verified FOR-SEC SQLite backup (requires the app to be stopped and explicit confirmation)."

    def add_arguments(self, parser):
        parser.add_argument("backup_file", help="Path to a SQLite backup made from this application.")
        parser.add_argument("--app-stopped", action="store_true", help="Confirm no server or worker is using this database.")
        parser.add_argument("--confirm", default="", help="Must exactly match the target database filename.")

    def handle(self, *args, **options):
        connection = connections["default"]
        if connection.vendor != "sqlite":
            raise CommandError("This recovery command only supports the configured SQLite database.")
        destination_name = str(connection.settings_dict["NAME"])
        if destination_name == ":memory:" or destination_name.startswith("file:"):
            raise CommandError("A file-backed SQLite database is required for recovery.")
        destination = Path(destination_name).resolve()
        source = Path(options["backup_file"]).resolve()
        if not source.is_file():
            raise CommandError("The selected backup file does not exist.")
        if not options["app_stopped"]:
            raise CommandError("Stop the Django server and workers, then supply --app-stopped.")
        if options["confirm"] != destination.name:
            raise CommandError(f"Explicit confirmation must be --confirm {destination.name}")

        try:
            source_db = _readonly_connection(source)
            try:
                integrity = source_db.execute("PRAGMA quick_check").fetchone()
                if not integrity or integrity[0] != "ok":
                    raise CommandError("The backup failed SQLite integrity verification.")
                tables = {row[0] for row in source_db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )}
                required_tables = {
                    "django_migrations", "personnel_employeeprofile",
                    "personnel_attendancerecord", "machine_auditevent",
                }
                if not required_tables.issubset(tables):
                    raise CommandError("This is not a recognized FOR-SEC database backup.")
                migration_rows = set(source_db.execute("SELECT app, name FROM django_migrations").fetchall())
                if ("machine", "0001_initial") not in migration_rows or ("personnel", "0001_initial") not in migration_rows:
                    raise CommandError("The backup does not contain the required FOR-SEC migrations.")
            finally:
                source_db.close()
        except OSError as exc:
            raise CommandError(f"Could not open the SQLite backup: {exc}") from exc

        connection.close()
        try:
            safety_copy = restore_sqlite_file(
                source, destination, settings.DATABASE_BACKUP_DIR,
                app_stopped=True, confirmed_name=options["confirm"],
            )
            connection.close()
            connection.ensure_connection()
            from machine.services import audit
            audit(None, "DATABASE_RESTORED", "Database", details={
                "source_filename": source.name,
                "safety_backup": safety_copy.name,
                "operator": getuser(),
            }, purpose_code="database_recovery")
        except Exception as exc:
            connection.close()
            raise CommandError(f"Restore failed. The original database was preserved or restored: {exc}") from exc
        self.stdout.write(self.style.SUCCESS(
            f"Database restored from {source.name}. A pre-restore backup was saved as {safety_copy.name}."
        ))
        self.stdout.write("Run `python manage.py migrate` to apply any newer migrations before restarting the application.")
