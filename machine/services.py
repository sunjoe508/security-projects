from itertools import combinations
from django.db import transaction
from .models import IdentityRecord, IdentityAttribute, DuplicateCandidate, AuditEvent, VerificationSession


def audit(actor, action, resource_type, resource_id="", details=None, purpose_code="demo"):
    # Application-level append-only convention; production should additionally use
    # restricted database permissions and external tamper-evident log storage.
    return AuditEvent.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        purpose_code=purpose_code,
        details=details or {},
    )


@transaction.atomic
def scan_duplicates(actor):
    records = list(IdentityRecord.objects.prefetch_related("attributes").all())
    found = []
    for left, right in combinations(records, 2):
        rule_codes = []
        explanations = []

        if left.reference_code == right.reference_code:
            # Normally prevented by the unique database constraint; retained as a
            # rule for imported datasets and future federated-source adapters.
            rule_codes.append("EXACT_REFERENCE_MATCH")
            explanations.append("Same reference code.")

        left_attrs = {(a.attribute_type, a.normalized_value) for a in left.attributes.all()}
        right_attrs = {(a.attribute_type, a.normalized_value) for a in right.attributes.all()}
        shared = left_attrs & right_attrs
        if any(kind == "demo_registration" for kind, _ in shared):
            rule_codes.append("SHARED_DEMO_REGISTRATION")
            explanations.append("Shared synthetic registration attribute.")
        if (
            left.given_name.casefold() == right.given_name.casefold()
            and left.family_name.casefold() == right.family_name.casefold()
            and left.date_of_birth == right.date_of_birth
        ):
            rule_codes.append("EXACT_DEMOGRAPHIC_MATCH")
            explanations.append("Exact name and date-of-birth match; this is only a candidate signal.")

        if not rule_codes:
            continue

        a, b = sorted([left, right], key=lambda record: str(record.id))
        candidate, created = DuplicateCandidate.objects.get_or_create(
            identity_a=a,
            identity_b=b,
            defaults={
                "rule_codes": rule_codes,
                "explanation": " ".join(explanations),
            },
        )
        if created:
            found.append(candidate)
    audit(actor, "DUPLICATE_SCAN_COMPLETED", "DuplicateCandidate", details={"new_candidates": len(found)})
    return found


def simulate_verification(actor, identity, method):
    # Deterministic and explicitly simulated. No camera, fingerprint, image, or
    # biometric template is read or processed by this provider.
    allowed = {"face", "fingerprint", "fallback"}
    if method not in allowed:
        raise ValueError("Unsupported verification method.")
    result = {
        "face": "inconclusive",
        "fingerprint": "review_required",
        "fallback": "verified",
    }[method]
    session = VerificationSession.objects.create(
        identity=identity,
        method=method,
        result=result,
        provider_mode="mock",
        created_by=actor,
    )
    audit(
        actor, "VERIFICATION_SIMULATED", "VerificationSession", session.id,
        details={"method": method, "result": result, "provider_mode": "mock"},
    )
    return session
