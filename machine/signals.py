import sys

from django.conf import settings
from django.db.models.signals import pre_migrate

_backup_created = False


def backup_before_migration(sender, using, **kwargs):
    global _backup_created
    if _backup_created or len(sys.argv) < 2 or sys.argv[1] != "migrate":
        return
    from django.db import connections
    connection = connections[using]
    if connection.vendor != "sqlite":
        return
    connection.ensure_connection()
    if not connection.introspection.table_names():
        return
    from .backups import create_database_backup
    create_database_backup()
    _backup_created = True


pre_migrate.connect(backup_before_migration, dispatch_uid="machine.backup_before_migration")
