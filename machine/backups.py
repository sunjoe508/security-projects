import sqlite3
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.db import connections


def _readonly_connection(database_path):
    database_path = str(database_path)
    if database_path.startswith("file:"):
        return sqlite3.connect(database_path + ("&" if "?" in database_path else "?") + "mode=ro", uri=True, timeout=5)
    uri = Path(database_path).resolve().as_uri() + "?mode=ro&immutable=1"
    return sqlite3.connect(uri, uri=True, timeout=5)


def _integrity_check(connection):
    result = connection.execute("PRAGMA quick_check").fetchone()
    return bool(result and result[0] == "ok")


def backup_sqlite_file(source_name, destination):
    source = _readonly_connection(source_name)
    target = sqlite3.connect(destination)
    try:
        if not _integrity_check(source):
            raise RuntimeError("SQLite integrity check failed for the database being backed up.")
        source.backup(target, pages=256, sleep=0.05)
        if not _integrity_check(target):
            raise RuntimeError("The generated SQLite backup failed integrity verification.")
    except Exception:
        target.close()
        source.close()
        Path(destination).unlink(missing_ok=True)
        raise
    target.close()
    source.close()
    return Path(destination)


def restore_sqlite_file(source_name, destination_name, backup_dir, *, app_stopped, confirmed_name):
    source_path = Path(source_name).resolve()
    destination_path = Path(destination_name).resolve()
    if not app_stopped:
        raise RuntimeError("Stop the application before restoring its database.")
    if confirmed_name != destination_path.name:
        raise RuntimeError(f"Explicit confirmation must match the target filename: {destination_path.name}")
    if source_path == destination_path or not source_path.is_file() or not destination_path.is_file():
        raise RuntimeError("Choose an existing, separate SQLite backup and database file.")
    for path in (destination_path, source_path):
        if Path(str(path) + "-wal").exists() or Path(str(path) + "-shm").exists():
            raise RuntimeError("SQLite WAL/SHM sidecar files exist. Stop the application cleanly before recovery.")
    source = _readonly_connection(source_path)
    try:
        if not _integrity_check(source):
            raise RuntimeError("The selected backup failed SQLite integrity verification.")
    finally:
        source.close()
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    safety_copy = backup_dir / f"pre-restore-{stamp}.sqlite3"
    backup_sqlite_file(destination_path, safety_copy)
    staged = destination_path.with_name(f".{destination_path.name}.{uuid.uuid4().hex}.restore")
    rollback = destination_path.with_name(f".{destination_path.name}.{uuid.uuid4().hex}.rollback")
    try:
        backup_sqlite_file(source_path, staged)
        os.replace(destination_path, rollback)
        try:
            os.replace(staged, destination_path)
        except Exception:
            os.replace(rollback, destination_path)
            raise
        rollback.unlink(missing_ok=True)
    except Exception:
        staged.unlink(missing_ok=True)
        if rollback.exists() and not destination_path.exists():
            os.replace(rollback, destination_path)
        raise
    return safety_copy


def create_database_backup(source_name=None):
    connection = connections["default"]
    if connection.vendor != "sqlite":
        raise RuntimeError("Automatic backups are currently configured for SQLite only.")
    connection.ensure_connection()
    source_name = str(source_name or connection.settings_dict["NAME"])
    backup_dir = Path(settings.DATABASE_BACKUP_DIR)
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    destination = backup_dir / f"machine-{stamp}.sqlite3"
    target = sqlite3.connect(destination)
    source = None
    try:
        if source_name == ":memory:" or (source_name.startswith("file:") and "mode=memory" in source_name):
            source = connection.connection
            owns_source = False
        elif source_name.startswith("file:"):
            source = sqlite3.connect(source_name, uri=True, timeout=5)
            owns_source = True
        else:
            source_uri = Path(source_name).resolve().as_uri() + "?mode=ro"
            source = sqlite3.connect(source_uri, uri=True, timeout=5)
            owns_source = True
        source.backup(target, pages=256, sleep=0.05)
        result = target.execute("PRAGMA quick_check").fetchone()
        if not result or result[0] != "ok":
            raise RuntimeError("The generated backup failed SQLite integrity verification.")
    except Exception:
        target.close()
        if source is not None and owns_source:
            source.close()
        destination.unlink(missing_ok=True)
        raise
    target.close()
    if source is not None and owns_source:
        source.close()
    return destination
