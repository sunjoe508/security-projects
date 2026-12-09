from datetime import date
from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from django.urls import reverse
from .models import IdentityRecord, IdentityAttribute, DuplicateCandidate, VerificationSession, InvestigationCase, AuditEvent
from .services import scan_duplicates, simulate_verification


class MachineTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="demo-officer", password="StrongDemoPassword-2026!", is_staff=True)
        self.client = Client()
        self.client.force_login(self.user)

    def create_identity(self, ref, given, family, dob):
        return IdentityRecord.objects.create(
            reference_code=ref, given_name=given, family_name=family,
            date_of_birth=dob, source_code="SYNTHETIC_DEMO"
        )

    def test_dashboard_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)

    def test_duplicate_scan_creates_candidate_for_shared_attribute(self):
        a = self.create_identity("TEST-001", "Amani", "Kito", date(1990, 4, 12))
        b = self.create_identity("TEST-002", "Other", "Person", date(1992, 2, 2))
        IdentityAttribute.objects.create(identity=a, attribute_type="demo_registration", normalized_value="REG-TEST-1")
        IdentityAttribute.objects.create(identity=b, attribute_type="demo_registration", normalized_value="REG-TEST-1")
        candidates = scan_duplicates(self.user)
        self.assertEqual(len(candidates), 1)
        self.assertIn("SHARED_DEMO_REGISTRATION", candidates[0].rule_codes)

    def test_mock_face_verification_is_inconclusive(self):
        identity = self.create_identity("TEST-003", "Zuri", "Malaika", date(1995, 11, 21))
        session = simulate_verification(self.user, identity, "face")
        self.assertEqual(session.result, "inconclusive")
        self.assertEqual(session.provider_mode, "mock")
        self.assertTrue(AuditEvent.objects.filter(action="VERIFICATION_SIMULATED").exists())

    def test_identity_list_is_available_to_staff(self):
        response = self.client.get(reverse("identity_list"))
        self.assertEqual(response.status_code, 200)

    def test_identity_update_saves_changes_and_audits_changed_fields(self):
        identity = self.create_identity("TEST-004", "Asha", "Mori", date(1991, 6, 5))
        response = self.client.post(reverse("identity_update", args=[identity.id]), {
            "reference_code": "TEST-004", "given_name": "Asha", "family_name": "Mori",
            "date_of_birth": "1991-06-05", "registration_status": "pending",
        })
        self.assertRedirects(response, reverse("identity_list"))
        identity.refresh_from_db()
        self.assertEqual(identity.registration_status, "pending")
        self.assertEqual(identity.source_code, "SYNTHETIC_DEMO")
        event = AuditEvent.objects.get(action="SYNTHETIC_IDENTITY_UPDATED")
        self.assertEqual(event.details["changed_fields"], ["registration_status"])

    def test_duplicate_review_records_status_reviewer_and_audit(self):
        a = self.create_identity("TEST-005", "Nia", "Mori", date(1989, 1, 2))
        b = self.create_identity("TEST-006", "Nia", "Mori", date(1989, 1, 2))
        candidate = DuplicateCandidate.objects.create(
            identity_a=a, identity_b=b, rule_codes=["EXACT_DEMOGRAPHIC_MATCH"],
            explanation="Synthetic test candidate.",
        )
        response = self.client.post(reverse("duplicate_review", args=[candidate.id]), {
            "review_status": "not_duplicate",
        })
        self.assertRedirects(response, reverse("duplicate_list"))
        candidate.refresh_from_db()
        self.assertEqual(candidate.review_status, "not_duplicate")
        self.assertEqual(candidate.reviewed_by, self.user)
        self.assertIsNotNone(candidate.resolved_at)
        self.assertTrue(AuditEvent.objects.filter(
            action="DUPLICATE_CANDIDATE_REVIEWED", details={"review_status": "not_duplicate"}
        ).exists())

    def test_duplicate_review_rejects_invalid_status(self):
        a = self.create_identity("TEST-007", "Tala", "Nuru", date(1990, 2, 3))
        b = self.create_identity("TEST-008", "Tala", "Nuru", date(1990, 2, 3))
        candidate = DuplicateCandidate.objects.create(
            identity_a=a, identity_b=b, rule_codes=[], explanation="Test candidate.",
        )
        response = self.client.post(reverse("duplicate_review", args=[candidate.id]), {
            "review_status": "arbitrary_value",
        })
        self.assertEqual(response.status_code, 200)
        candidate.refresh_from_db()
        self.assertEqual(candidate.review_status, "open")
        self.assertFalse(AuditEvent.objects.filter(action="DUPLICATE_CANDIDATE_REVIEWED").exists())

    def test_needs_more_information_remains_unresolved(self):
        a = self.create_identity("TEST-011", "Mala", "Nuru", date(1993, 5, 6))
        b = self.create_identity("TEST-012", "Mala", "Nuru", date(1993, 5, 6))
        candidate = DuplicateCandidate.objects.create(
            identity_a=a, identity_b=b, rule_codes=[], explanation="Test candidate.",
        )
        response = self.client.post(reverse("duplicate_review", args=[candidate.id]), {
            "review_status": "needs_more_info",
        })
        self.assertRedirects(response, reverse("duplicate_list"))
        candidate.refresh_from_db()
        self.assertIsNone(candidate.resolved_at)
        dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(dashboard.context["candidate_count"], 1)

    def test_case_creation_reuses_existing_unresolved_case(self):
        a = self.create_identity("TEST-009", "Zuri", "Kito", date(1992, 3, 4))
        b = self.create_identity("TEST-010", "Zuri", "Kito", date(1992, 3, 4))
        candidate = DuplicateCandidate.objects.create(
            identity_a=a, identity_b=b, rule_codes=[], explanation="Test candidate.",
        )
        existing = InvestigationCase.objects.create(
            case_reference="CASE-EXISTING", candidate=candidate, title="Existing review",
            created_by=self.user,
        )
        response = self.client.post(reverse("case_create_from_candidate", args=[candidate.id]))
        self.assertRedirects(response, reverse("case_list"))
        self.assertEqual(InvestigationCase.objects.filter(candidate=candidate).count(), 1)
        self.assertTrue(AuditEvent.objects.filter(
            action="CASE_REUSED", resource_id=str(existing.id)
        ).exists())

    def test_case_cannot_be_resolved_without_resolution_code(self):
        case = InvestigationCase.objects.create(
            case_reference="CASE-NEEDS-OUTCOME", title="Outcome required", created_by=self.user,
        )
        response = self.client.post(reverse("case_resolve", args=[case.id]), {
            "status": "resolved", "resolution_code": "", "resolution_notes": "",
        })
        self.assertEqual(response.status_code, 200)
        case.refresh_from_db()
        self.assertEqual(case.status, "open")
        self.assertIsNone(case.closed_at)

    def test_case_resolution_saves_outcome_and_closed_time(self):
        case = InvestigationCase.objects.create(
            case_reference="CASE-RESOLVE", title="Resolve me", created_by=self.user,
        )
        response = self.client.post(reverse("case_resolve", args=[case.id]), {
            "status": "resolved", "resolution_code": "not_duplicate", "resolution_notes": "Reviewed synthetic data.",
        })
        self.assertRedirects(response, reverse("case_list"))
        case.refresh_from_db()
        self.assertEqual(case.status, "resolved")
        self.assertEqual(case.resolution_code, "not_duplicate")
        self.assertIsNotNone(case.closed_at)
        self.assertTrue(AuditEvent.objects.filter(
            action="CASE_UPDATED", resource_id=str(case.id),
        ).exists())

    def test_case_can_be_assigned_to_staff_member(self):
        case = InvestigationCase.objects.create(
            case_reference="CASE-ASSIGN", title="Assign me", created_by=self.user,
        )
        response = self.client.post(reverse("case_resolve", args=[case.id]), {
            "status": "in_review", "assigned_to": str(self.user.id),
            "resolution_code": "", "resolution_notes": "",
        })
        self.assertRedirects(response, reverse("case_list"))
        case.refresh_from_db()
        self.assertEqual(case.assigned_to, self.user)

    def test_reopening_case_clears_closed_at(self):
        from django.utils import timezone
        case = InvestigationCase.objects.create(
            case_reference="CASE-REOPEN", title="Reopen me", created_by=self.user,
            status="resolved", resolution_code="insufficient_evidence", closed_at=timezone.now(),
        )
        response = self.client.post(reverse("case_resolve", args=[case.id]), {
            "status": "in_review", "resolution_code": "", "resolution_notes": "Need another review",
        })
        self.assertRedirects(response, reverse("case_list"))
        case.refresh_from_db()
        self.assertEqual(case.status, "in_review")
        self.assertIsNone(case.closed_at)
