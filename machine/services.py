from .models import AuditEvent


def audit(actor, action, resource_type, resource_id="", details=None,
          purpose_code="personnel_management"):
    """Append an application audit event without exposing edit operations."""
    return AuditEvent.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        purpose_code=purpose_code,
        details=details or {},
    )
