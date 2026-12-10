from django.apps import AppConfig

class MachineConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "machine"
    verbose_name = "Audit and backups"

    def ready(self):
        from . import signals  # noqa: F401
