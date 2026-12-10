from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models.signals import pre_save
from django.dispatch import receiver


@receiver(pre_save, sender=get_user_model())
def enforce_single_administrator(sender, instance, **kwargs):
    if not instance.is_superuser:
        return
    other_superusers = sender._default_manager.filter(is_superuser=True)
    if instance.pk:
        other_superusers = other_superusers.exclude(pk=instance.pk)
    if other_superusers.exists():
        raise ValidationError("FOR-SEC permits only one administrator account.")
