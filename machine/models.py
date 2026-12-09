import uuid
from django.conf import settings
from django.db import models


class IdentityRecord(models.Model):
    STATUS_CHOICES = [
        ("active", "Active"),
        ("pending", "Pending review"),
        ("suspended", "Suspended in demo"),
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference_code = models.CharField(max_length=32, unique=True)
    given_name = models.CharField(max_length=80)
    family_name = models.CharField(max_length=80)
    date_of_birth = models.DateField()
    registration_status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="active")
    source_code = models.CharField(max_length=40, default="SYNTHETIC_DEMO")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["reference_code"]

    def __str__(self):
        return f"{self.reference_code} — {self.given_name} {self.family_name}"


class IdentityAttribute(models.Model):
    ATTRIBUTE_CHOICES = [
        ("demo_registration", "Demo registration reference"),
        ("email_alias", "Fictional email alias"),
    ]
    identity = models.ForeignKey(IdentityRecord, on_delete=models.CASCADE, related_name="attributes")
    attribute_type = models.CharField(max_length=32, choices=ATTRIBUTE_CHOICES)
    normalized_value = models.CharField(max_length=120)
    source_code = models.CharField(max_length=40, default="SYNTHETIC_DEMO")
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["attribute_type", "normalized_value"])]


class DuplicateCandidate(models.Model):
    STATUS_CHOICES = [
        ("open", "Open"),
        ("confirmed_duplicate", "Confirmed duplicate"),
        ("not_duplicate", "Not a duplicate"),
        ("needs_more_info", "Needs more information"),
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    identity_a = models.ForeignKey(IdentityRecord, on_delete=models.PROTECT, related_name="candidate_as")
    identity_b = models.ForeignKey(IdentityRecord, on_delete=models.PROTECT, related_name="candidate_bs")
    rule_codes = models.JSONField(default=list)
    explanation = models.TextField()
    review_status = models.CharField(max_length=24, choices=STATUS_CHOICES, default="open")
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~models.Q(identity_a=models.F("identity_b")), name="candidate_records_differ"),
            models.UniqueConstraint(fields=["identity_a", "identity_b"], name="unique_candidate_pair"),
        ]
        ordering = ["-created_at"]


class VerificationSession(models.Model):
    METHOD_CHOICES = [
        ("face", "Face (simulated)"),
        ("fingerprint", "Fingerprint (simulated)"),
        ("fallback", "Non-biometric fallback (simulated)"),
    ]
    RESULT_CHOICES = [
        ("verified", "Verified in simulation"),
        ("not_verified", "Not verified in simulation"),
        ("inconclusive", "Inconclusive"),
        ("unavailable", "Unavailable"),
        ("review_required", "Review required"),
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    identity = models.ForeignKey(IdentityRecord, on_delete=models.PROTECT, related_name="verification_sessions")
    method = models.CharField(max_length=16, choices=METHOD_CHOICES)
    result = models.CharField(max_length=20, choices=RESULT_CHOICES)
    provider_mode = models.CharField(max_length=16, default="mock")
    purpose_code = models.CharField(max_length=64, default="demo_identity_check")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)


class InvestigationCase(models.Model):
    STATUS_CHOICES = [
        ("open", "Open"),
        ("in_review", "In review"),
        ("resolved", "Resolved"),
    ]
    RESOLUTION_CHOICES = [
        ("", "Not resolved"),
        ("record_corrected", "Record corrected"),
        ("not_duplicate", "Not a duplicate"),
        ("duplicate_confirmed", "Duplicate confirmed after review"),
        ("insufficient_evidence", "Insufficient evidence"),
    ]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case_reference = models.CharField(max_length=32, unique=True)
    candidate = models.ForeignKey(DuplicateCandidate, null=True, blank=True, on_delete=models.PROTECT)
    title = models.CharField(max_length=160)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="open")
    resolution_code = models.CharField(max_length=32, choices=RESOLUTION_CHOICES, blank=True, default="")
    resolution_notes = models.TextField(blank=True)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="created_cases")
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class AuditEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=80)
    resource_type = models.CharField(max_length=80)
    resource_id = models.CharField(max_length=80, blank=True)
    purpose_code = models.CharField(max_length=64, default="demo")
    correlation_id = models.UUIDField(default=uuid.uuid4, editable=False)
    details = models.JSONField(default=dict)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]
