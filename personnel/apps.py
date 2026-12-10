from django.apps import AppConfig


class PersonnelConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "personnel"
    verbose_name = "Personnel and attendance"

    def ready(self):
        from . import signals  # noqa: F401
