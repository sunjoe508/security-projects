from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import AuditEvent
from .services import audit


class AuditTrailTests(TestCase):
    def test_audit_records_actor_and_personnel_purpose(self):
        user = get_user_model().objects.create_user(
            username="employee-audit", password="TestPass-2026!"
        )

        event = audit(user, "EMPLOYEE_PROFILE_VIEWED", "EmployeeProfile", 7)

        self.assertEqual(event.actor, user)
        self.assertEqual(event.resource_id, "7")
        self.assertEqual(event.purpose_code, "personnel_management")

    def test_anonymous_system_event_has_no_actor(self):
        event = audit(None, "SYSTEM_TASK_COMPLETED", "System")

        self.assertIsNone(event.actor)
        self.assertIsInstance(event, AuditEvent)
