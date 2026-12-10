import csv
import io
import sqlite3
import shutil
import tempfile
import zipfile
from datetime import datetime, time
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django_otp.oath import TOTP
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from machine.models import AuditEvent
from .imports import parse_import_file
from .models import AttendanceRecord, EmployeeProfile
from .services import clock_in, clock_out
from machine.backups import create_database_backup, restore_sqlite_file


class PersonnelWorkflowTests(TestCase):
    def setUp(self):
        self.media_dir = tempfile.mkdtemp(prefix="machine-media-")
        self.media_override = override_settings(MEDIA_ROOT=self.media_dir)
        self.media_override.enable()
        self.addCleanup(self.media_override.disable)
        self.addCleanup(shutil.rmtree, self.media_dir, ignore_errors=True)
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username="admin", password="TestPass-2026!", email="admin@example.test"
        )
        self.employee_user = User.objects.create_user(username="employee-one", password="TestPass-2026!")
        self.other_user = User.objects.create_user(username="employee-two", password="TestPass-2026!")
        self.employee = EmployeeProfile.objects.create(
            user=self.employee_user, employee_number="EMP-001", first_name="Asha", last_name="Mori",
            department="Operations", job_title="Coordinator", date_employed=timezone.localdate(),
        )
        self.other_employee = EmployeeProfile.objects.create(
            user=self.other_user, employee_number="EMP-002", first_name="Nia", last_name="Kito",
            department="Finance", job_title="Analyst", date_employed=timezone.localdate(),
        )
        self.client = Client()
        self.client.force_login(self.admin)
        self.admin_otp = TOTPDevice.objects.create(user=self.admin, name="default", key="1" * 40, confirmed=True)
        backup_device = StaticDevice.objects.create(user=self.admin, name="backup")
        StaticToken.objects.create(device=backup_device, token=StaticToken.random_token())
        session = self.client.session
        session["otp_device_id"] = self.admin_otp.persistent_id
        session.save()

    def make_png(self, name="portrait.png", color="navy"):
        output = io.BytesIO()
        Image.new("RGB", (900, 600), color=color).save(output, "PNG")
        return SimpleUploadedFile(name, output.getvalue(), content_type="image/png")

    def test_admin_screens_render(self):
        for url_name in [
            "personnel_dashboard", "personnel_employee_list", "personnel_attendance_list",
            "personnel_attendance_report", "personnel_import_list",
        ]:
            response = self.client.get(reverse(url_name))
            self.assertEqual(response.status_code, 200, url_name)
        self.assertContains(self.client.get(reverse("personnel_dashboard")), "2")

    def test_admin_can_issue_temporary_employee_password_once(self):
        response = self.client.post(reverse("personnel_employee_passwords"), {"employee": self.employee.id})
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIsNotNone(response.context["temporary_password"])
        password = response.context["temporary_password"]
        self.employee_user.refresh_from_db()
        self.employee.refresh_from_db()
        self.assertTrue(check_password(password, self.employee_user.password))
        self.assertTrue(self.employee.must_change_password)
        event = AuditEvent.objects.get(action="EMPLOYEE_PASSWORD_RESET")
        self.assertNotIn(password, str(event.details))

    def test_temporary_employee_password_requires_change_before_app_access(self):
        self.employee.must_change_password = True
        self.employee.save(update_fields=["must_change_password"])
        self.client.force_login(self.employee_user)
        response = self.client.get(reverse("personnel_my_attendance"))
        self.assertRedirects(response, reverse("employee_password_change"))
        response = self.client.post(reverse("employee_password_change"), {
            "old_password": "TestPass-2026!", "new_password1": "Replacement-Pass-2026!",
            "new_password2": "Replacement-Pass-2026!",
        })
        self.assertRedirects(response, reverse("personnel_my_attendance"))
        self.employee.refresh_from_db()
        self.assertFalse(self.employee.must_change_password)

    def test_employee_cannot_issue_another_employee_password(self):
        self.client.force_login(self.employee_user)
        self.assertEqual(self.client.get(reverse("personnel_employee_passwords")).status_code, 403)

    def test_admin_password_only_session_must_reauthenticate_before_mfa_setup(self):
        client = Client()
        client.force_login(self.admin)
        response = client.get(reverse("personnel_dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("two_factor:login"), response["Location"])
        self.assertEqual(parse_qs(urlparse(response["Location"]).query)["next"], [reverse("two_factor:setup")])

    def test_first_admin_totp_setup_page_uses_local_templates(self):
        TOTPDevice.objects.filter(user=self.admin).delete()
        client = Client()
        client.force_login(self.admin)
        response = client.get(reverse("two_factor:setup"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Two-Factor Authentication")
        self.assertNotContains(response, "cdnjs.cloudflare.com")

    def test_admin_must_generate_backup_tokens_before_personnel_access(self):
        StaticDevice.objects.filter(user=self.admin).delete()
        response = self.client.get(reverse("personnel_dashboard"))
        self.assertRedirects(response, reverse("two_factor:backup_tokens"))
        response = self.client.post(reverse("two_factor:backup_tokens"))
        self.assertEqual(response.status_code, 302)
        self.assertGreater(StaticToken.objects.filter(device__user=self.admin).count(), 0)
        self.assertEqual(self.client.get(reverse("personnel_dashboard")).status_code, 200)

    def test_employee_login_remains_password_based(self):
        client = Client()
        client.get(reverse("login"))
        response = client.post(reverse("login"), {"auth-username": "employee-one",
                                                   "auth-password": "TestPass-2026!",
                                                   "login_view-current_step": "auth"})
        self.assertEqual(response.status_code, 302)

    def test_admin_login_requires_a_valid_totp_code(self):
        client = Client()
        client.get(reverse("login"))
        response = client.post(reverse("login"), {
            "login_view-current_step": "auth",
            "auth-username": "admin",
            "auth-password": "TestPass-2026!",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "token-otp_token")
        totp = TOTP(self.admin_otp.bin_key, self.admin_otp.step, self.admin_otp.t0,
                    self.admin_otp.digits, self.admin_otp.drift)
        totp.time = timezone.now().timestamp()
        response = client.post(reverse("login"), {
            "login_view-current_step": "token",
            "token-otp_token": str(totp.token()),
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(client.get(reverse("personnel_dashboard")).status_code, 200)

    def test_terminated_employee_cannot_open_personnel_pages_or_photos(self):
        self.employee.employment_status = "terminated"
        self.employee.save(update_fields=["employment_status"])
        self.client.force_login(self.employee_user)
        self.assertEqual(self.client.get(reverse("personnel_my_attendance")).status_code, 403)
        self.assertEqual(self.client.get(reverse("personnel_employee_detail", args=[self.employee.id])).status_code, 403)
        self.assertEqual(self.client.get(reverse("personnel_employee_photo", args=[self.employee.id])).status_code, 403)

    @override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
    def test_repeated_bad_logins_are_throttled(self):
        client = Client()
        client.get(reverse("login"))
        response = None
        for _ in range(5):
            response = client.post(reverse("login"), {
                "auth-username": "target-account", "auth-password": "incorrect-password",
                "login_view-current_step": "auth",
            }, REMOTE_ADDR="192.0.2.45")
        self.assertEqual(response.status_code, 429)

    def test_staff_flag_alone_does_not_grant_personnel_access(self):
        staff_user = get_user_model().objects.create_user(
            username="unassigned-staff", password="TestPass-2026!", is_staff=True
        )
        self.client.force_login(staff_user)
        self.assertEqual(
            self.client.get(reverse("personnel_employee_list")).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse("personnel_import_list")).status_code, 403
        )
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_only_one_superuser_can_exist(self):
        with self.assertRaises(ValidationError):
            get_user_model().objects.create_superuser(
                username="second-admin", password="TestPass-2026!",
                email="second@example.test",
            )

    def test_login_landing_is_separated_by_account_type(self):
        self.assertRedirects(
            self.client.get(reverse("portal_home")),
            reverse("personnel_dashboard"),
        )
        self.client.force_login(self.employee_user)
        self.assertRedirects(
            self.client.get(reverse("portal_home")),
            reverse("personnel_my_attendance"),
        )

    def test_identity_simulation_routes_are_removed(self):
        for path in ("/identities/", "/verification/", "/duplicates/", "/cases/"):
            self.assertEqual(self.client.get(path).status_code, 404)

    @override_settings(PERSONNEL_WORK_START="09:00", PERSONNEL_LATE_GRACE_MINUTES=10)
    def test_dashboard_does_not_count_absences_before_lateness_cutoff(self):
        today = timezone.localdate()
        before_start = timezone.make_aware(datetime.combine(today, time(8, 30)))
        after_cutoff = timezone.make_aware(datetime.combine(today, time(9, 11)))
        with patch("personnel.views.timezone.now", return_value=before_start):
            before = self.client.get(reverse("personnel_dashboard"))
        with patch("personnel.views.timezone.now", return_value=after_cutoff):
            after = self.client.get(reverse("personnel_dashboard"))
        self.assertEqual(before.context["absent_today"], 0)
        self.assertEqual(after.context["absent_today"], 2)

    def test_employee_can_view_only_own_profile_and_attendance(self):
        self.client.force_login(self.employee_user)
        own = self.client.get(reverse("personnel_employee_detail", args=[self.employee.id]))
        other = self.client.get(reverse("personnel_employee_detail", args=[self.other_employee.id]))
        attendance = self.client.get(reverse("personnel_my_attendance"))
        self.assertEqual(own.status_code, 200)
        self.assertEqual(other.status_code, 403)
        self.assertEqual(attendance.status_code, 200)
        self.assertEqual(self.client.get(reverse("personnel_attendance_list")).status_code, 403)

    def test_employee_creation_and_case_insensitive_identifier_validation(self):
        response = self.client.post(reverse("personnel_employee_create"), {
            "user": "", "employee_number": "EMP-NEW", "first_name": "Tala", "last_name": "Nuru",
            "department": "Support", "job_title": "Officer", "phone": "+254 700 000 000",
            "email": "tala@example.test", "employment_status": "active",
            "date_employed": timezone.localdate().isoformat(),
        })
        self.assertEqual(response.status_code, 302)
        self.assertTrue(EmployeeProfile.objects.filter(employee_number="EMP-NEW").exists())
        response = self.client.post(reverse("personnel_employee_create"), {
            "user": "", "employee_number": "emp-new", "first_name": "Another", "last_name": "Person",
            "department": "Support", "job_title": "Officer", "phone": "", "email": "",
            "employment_status": "active", "date_employed": timezone.localdate().isoformat(),
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "identification number already exists")

    def test_employee_cannot_access_other_employee_photo(self):
        self.other_employee.photo.save("other.png", self.make_png("other.png"), save=True)
        self.client.force_login(self.employee_user)
        response = self.client.get(reverse("personnel_employee_photo", args=[self.other_employee.id]))
        self.assertEqual(response.status_code, 403)

    def test_employee_can_view_own_photo(self):
        self.employee.photo.save("self.png", self.make_png("self.png"), save=True)
        self.client.force_login(self.employee_user)
        response = self.client.get(reverse("personnel_employee_photo", args=[self.employee.id]))
        self.assertEqual(response.status_code, 200)

    def test_profile_photo_is_resized_saved_and_served_privately(self):
        response = self.client.post(reverse("personnel_employee_edit", args=[self.employee.id]), {
            "user": self.employee_user.id, "employee_number": "EMP-001", "first_name": "Asha",
            "last_name": "Mori", "department": "Operations", "job_title": "Coordinator",
            "phone": "", "email": "", "employment_status": "active",
            "date_employed": timezone.localdate().isoformat(),
            "photo": self.make_png(),
        })
        self.assertEqual(response.status_code, 302)
        self.employee.refresh_from_db()
        with Image.open(self.employee.photo.path) as photo:
            self.assertLessEqual(max(photo.size), 512)
        result = self.client.get(reverse("personnel_employee_photo", args=[self.employee.id]))
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result["Content-Type"], "image/png")
        self.assertEqual(result["Cache-Control"], "private, no-store")

    def test_replacing_profile_photo_updates_employee_record(self):
        self.employee.photo.save("initial.png", self.make_png("initial.png"), save=True)
        old_path = self.employee.photo.path
        response = self.client.post(reverse("personnel_employee_edit", args=[self.employee.id]), {
            "user": self.employee_user.id, "employee_number": "EMP-001", "first_name": "Asha",
            "last_name": "Mori", "department": "Operations", "job_title": "Coordinator",
            "phone": "", "email": "", "employment_status": "active",
            "date_employed": timezone.localdate().isoformat(), "photo": self.make_png("replacement.png", "red"),
        })
        self.assertEqual(response.status_code, 302)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.photo.name.rsplit("/", 1)[-1], "replacement.png")
        self.assertTrue(self.employee.photo.storage.exists(self.employee.photo.name))

    def test_invalid_image_upload_is_rejected(self):
        bad = SimpleUploadedFile("bad.png", b"not an image", content_type="image/png")
        response = self.client.post(reverse("personnel_employee_edit", args=[self.employee.id]), {
            "user": self.employee_user.id, "employee_number": "EMP-001", "first_name": "Asha",
            "last_name": "Mori", "department": "Operations", "job_title": "Coordinator",
            "phone": "", "email": "", "employment_status": "active",
            "date_employed": timezone.localdate().isoformat(),
            "photo": bad,
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Upload a valid image")

    @override_settings(PERSONNEL_WORK_START="09:00", PERSONNEL_LATE_GRACE_MINUTES=10,
                       PERSONNEL_MIN_HALF_DAY_MINUTES=240)
    def test_clock_in_out_and_duplicate_protection(self):
        today = timezone.localdate()
        start = timezone.make_aware(datetime.combine(today, time(9, 5)))
        end = timezone.make_aware(datetime.combine(today, time(17, 5)))
        with patch("personnel.services.timezone.now", return_value=start):
            record = clock_in(self.employee, self.employee_user)
            self.assertEqual(record.status, "present")
            with self.assertRaises(ValueError):
                clock_in(self.employee, self.employee_user)
        with patch("personnel.services.timezone.now", return_value=end):
            closed = clock_out(self.employee, self.employee_user)
        self.assertEqual(closed.worked_minutes, 480)
        self.assertEqual(closed.worked_hours_display, "8h 00m")
        with patch("personnel.services.timezone.now", return_value=end):
            with self.assertRaises(ValueError):
                clock_out(self.employee, self.employee_user)
        self.assertEqual(AttendanceRecord.objects.filter(employee=self.employee, work_date=today).count(), 1)

    @override_settings(PERSONNEL_WORK_START="09:00", PERSONNEL_LATE_GRACE_MINUTES=10,
                       PERSONNEL_MIN_HALF_DAY_MINUTES=240)
    def test_employee_clocking_views_record_audit_events(self):
        self.client.force_login(self.employee_user)
        today = timezone.localdate()
        start = timezone.make_aware(datetime.combine(today, time(9, 5)))
        end = timezone.make_aware(datetime.combine(today, time(17, 5)))
        with patch("personnel.services.timezone.now", return_value=start):
            in_response = self.client.post(reverse("personnel_attendance_clock", args=["in"]))
        self.assertRedirects(in_response, reverse("personnel_my_attendance"))
        with patch("personnel.services.timezone.now", return_value=end):
            out_response = self.client.post(reverse("personnel_attendance_clock", args=["out"]))
        self.assertRedirects(out_response, reverse("personnel_my_attendance"))
        record = AttendanceRecord.objects.get(employee=self.employee, work_date=today)
        self.assertEqual(record.worked_hours_display, "8h 00m")
        self.assertTrue(AuditEvent.objects.filter(action="ATTENDANCE_CLOCKED_IN").exists())
        self.assertTrue(AuditEvent.objects.filter(action="ATTENDANCE_CLOCKED_OUT").exists())

    @override_settings(PERSONNEL_WORK_START="09:00", PERSONNEL_LATE_GRACE_MINUTES=10)
    def test_late_clock_in_is_reported(self):
        today = timezone.localdate()
        moment = timezone.make_aware(datetime.combine(today, time(9, 15)))
        with patch("personnel.services.timezone.now", return_value=moment):
            record = clock_in(self.employee, self.employee_user)
        self.assertEqual(record.status, "late")
        self.assertTrue(record.is_late)

    def test_attendance_report_exports_csv_xlsx_and_pdf(self):
        now = timezone.now()
        AttendanceRecord.objects.create(employee=self.employee, work_date=timezone.localdate(),
                                        clock_in=now, status="present")
        for export_format, content_type in [
            ("csv", "text/csv; charset=utf-8"),
            ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            ("pdf", "application/pdf"),
        ]:
            response = self.client.get(reverse("personnel_attendance_report"), {"format": export_format})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], content_type)
            self.assertGreater(len(response.content), 100)

    def test_report_late_filter_only_includes_late_records(self):
        today = timezone.localdate()
        late_time = timezone.make_aware(datetime.combine(today, time(9, 30)))
        on_time = timezone.make_aware(datetime.combine(today, time(8, 55)))
        late = AttendanceRecord.objects.create(employee=self.employee, work_date=today, clock_in=late_time, status="late")
        other = AttendanceRecord.objects.create(employee=self.other_employee, work_date=today, clock_in=on_time, status="present")
        response = self.client.get(reverse("personnel_attendance_report"), {"late": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row.id for row in response.context["records"]], [late.id])

    def test_attendance_filter_and_admin_correction_are_audited(self):
        yesterday = timezone.localdate() - timezone.timedelta(days=1)
        today = timezone.localdate()
        first = AttendanceRecord.objects.create(employee=self.employee, work_date=yesterday, status="absent")
        response = self.client.get(reverse("personnel_attendance_list"), {"date": today.isoformat()})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["records"]), 0)
        response = self.client.post(reverse("personnel_attendance_edit", args=[first.id]), {
            "employee": self.employee.id, "work_date": yesterday.isoformat(), "clock_in": "",
            "clock_out": "", "status": "absent", "notes": "Approved leave",
        })
        self.assertEqual(response.status_code, 302)
        first.refresh_from_db()
        self.assertEqual(first.notes, "Approved leave")
        self.assertTrue(AuditEvent.objects.filter(action="ATTENDANCE_CORRECTED", resource_id=str(first.id)).exists())

    def test_employee_import_csv_preview_and_commit(self):
        content = ("employee_number,first_name,last_name,department,job_title,date_employed,email\n"
                   "EMP-100,Zuri,Baraka,Finance,Clerk,2024-02-03,zuri@example.test\n").encode()
        response = self.client.post(reverse("personnel_import_list"),
                                    {"source_file": SimpleUploadedFile("staff.csv", content, content_type="text/csv")})
        self.assertEqual(response.status_code, 302)
        batch = self._latest_import()
        response = self.client.post(reverse("personnel_import_preview", args=[batch.id]), {
            "map_employee_number": "employee_number", "map_first_name": "first_name",
            "map_last_name": "last_name", "map_department": "department", "map_job_title": "job_title",
            "map_date_employed": "date_employed", "map_phone": "", "map_email": "email",
            "map_employment_status": "",
        })
        self.assertEqual(response.status_code, 302)
        batch.refresh_from_db()
        self.assertEqual(batch.state, "previewed")
        self.assertEqual(batch.report["valid_count"], 1)
        preview = self.client.get(reverse("personnel_import_preview", args=[batch.id]))
        self.assertEqual(preview.status_code, 200)
        response = self.client.post(reverse("personnel_import_commit", args=[batch.id]), {"duplicate_mode": "skip"})
        self.assertEqual(response.status_code, 302)
        batch.refresh_from_db()
        self.assertEqual(batch.state, "completed")
        self.assertEqual(batch.report["created"], 1)
        self.assertTrue(EmployeeProfile.objects.filter(employee_number="EMP-100").exists())
        self.assertTrue(AuditEvent.objects.filter(action="EMPLOYEE_IMPORT_COMPLETED").exists())

    def test_employee_import_duplicate_update_policy(self):
        existing = EmployeeProfile.objects.create(employee_number="EMP-DUP", first_name="Old", last_name="Name",
            department="Ops", job_title="Role", date_employed=timezone.localdate())
        content = ("employee_number,first_name,last_name,department,job_title,date_employed\n"
                   "EMP-DUP,New,Name,Finance,Analyst,2024-02-03\n").encode()
        batch = self._upload_and_preview(content)
        self.client.post(reverse("personnel_import_commit", args=[batch.id]), {"duplicate_mode": "update"})
        existing.refresh_from_db()
        self.assertEqual(existing.first_name, "New")
        self.assertEqual(EmployeeProfile.objects.filter(employee_number="EMP-DUP").count(), 1)

    def test_employee_import_skip_policy_and_invalid_rows_are_summarized(self):
        EmployeeProfile.objects.create(employee_number="EMP-DUP2", first_name="Existing", last_name="Person",
            department="Ops", job_title="Role", date_employed=timezone.localdate())
        content = ("employee_number,first_name,last_name,department,job_title,date_employed\n"
                   "EMP-DUP2,New,Person,Finance,Analyst,2024-02-03\n"
                   "EMP-BAD,,,Finance,Analyst,bad-date\n").encode()
        batch = self._upload_and_preview(content)
        self.assertEqual(batch.report["valid_count"], 1)
        self.assertEqual(len(batch.report["errors"]), 1)
        self.client.post(reverse("personnel_import_commit", args=[batch.id]), {"duplicate_mode": "skip"})
        existing = EmployeeProfile.objects.get(employee_number="EMP-DUP2")
        self.assertEqual(existing.first_name, "Existing")
        batch.refresh_from_db()
        self.assertEqual(batch.report["skipped"], 1)
        self.assertEqual(batch.report["invalid"], 1)

    def test_xlsx_employee_import_is_readable(self):
        from openpyxl import Workbook
        from .imports import parse_import_file
        output = io.BytesIO()
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["employee_number", "first_name"])
        sheet.append(["EMP-XLSX", "Tala"])
        workbook.save(output)
        headers, rows, source_table = parse_import_file(io.BytesIO(output.getvalue()), "staff.xlsx")
        self.assertEqual(headers, ["employee_number", "first_name"])
        self.assertEqual(rows[0]["first_name"], "Tala")
        self.assertEqual(source_table, "")

    def test_zip_import_preview_and_confirm_flow(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("employees.csv", "employee_number,first_name,last_name,department,job_title,date_employed\nEMP-ZIP,Nia,Kito,Finance,Analyst,2025-01-10\n")
        response = self.client.post(reverse("personnel_import_list"), {
            "source_file": SimpleUploadedFile("employees.zip", output.getvalue(), content_type="application/zip")
        })
        self.assertEqual(response.status_code, 302)
        batch = self._latest_import()
        self.assertIn("employee_number", batch.column_headers)
        batch = self._upload_zip_preview(batch)
        self.assertEqual(batch.report["valid_count"], 1)
        self.client.post(reverse("personnel_import_commit", args=[batch.id]), {"duplicate_mode": "skip"})
        self.assertTrue(EmployeeProfile.objects.filter(employee_number="EMP-ZIP").exists())

    def test_sqlite_file_import_reads_employee_table_without_replacing_database(self):
        from pathlib import Path
        source_path = Path(self.media_dir) / "employees.sqlite3"
        database = sqlite3.connect(source_path)
        database.execute("CREATE TABLE employees (employee_number TEXT, first_name TEXT, last_name TEXT, department TEXT, job_title TEXT, date_employed TEXT)")
        database.execute("INSERT INTO employees VALUES ('EMP-DB', 'Amani', 'Nuru', 'Engineering', 'Developer', '2025-03-04')")
        database.commit()
        database.close()
        source_bytes = source_path.read_bytes()
        existing_employee_count = EmployeeProfile.objects.count()
        response = self.client.post(reverse("personnel_import_list"), {
            "source_file": SimpleUploadedFile("employees.sqlite3", source_bytes, content_type="application/octet-stream")
        })
        self.assertEqual(response.status_code, 302)
        batch = self._latest_import()
        self.assertEqual(batch.column_headers[0], "employee_number")
        self.assertEqual(batch.source_table, "employees")
        self._upload_zip_preview(batch)
        response = self.client.post(reverse("personnel_import_commit", args=[batch.id]), {"duplicate_mode": "skip"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(EmployeeProfile.objects.filter(employee_number="EMP-DB").exists())
        self.assertEqual(EmployeeProfile.objects.count(), existing_employee_count + 1)

    def test_unsupported_import_extension_is_rejected(self):
        response = self.client.post(reverse("personnel_import_list"), {
            "source_file": SimpleUploadedFile("backup.sql", b"DROP TABLE users;", content_type="text/plain")
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Supported imports are CSV, XLSX, SQLite, or ZIP")

    def test_admin_can_cancel_staged_import_and_remove_upload(self):
        from .models import EmployeeImportBatch
        content = b"employee_number,first_name,last_name,department,job_title,date_employed\nEMP-CANCEL,Asha,Mori,Ops,Officer,2024-01-01\n"
        self.client.post(reverse("personnel_import_list"), {
            "source_file": SimpleUploadedFile("cancel.csv", content, content_type="text/csv")
        })
        batch = EmployeeImportBatch.objects.latest("created_at")
        path = batch.source_file.path
        response = self.client.post(reverse("personnel_import_cancel", args=[batch.id]))
        self.assertRedirects(response, reverse("personnel_import_list"))
        batch.refresh_from_db()
        self.assertEqual(batch.state, "failed")
        self.assertFalse(batch.source_file)
        self.assertFalse(__import__("os").path.exists(path))

    def test_employee_cannot_access_import_tools(self):
        self.client.force_login(self.employee_user)
        self.assertEqual(self.client.get(reverse("personnel_import_list")).status_code, 403)

    def test_employee_cannot_open_administrator_pages(self):
        self.client.force_login(self.employee_user)
        self.assertEqual(self.client.get(reverse("personnel_dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("personnel_import_list")).status_code, 403)
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_database_backup_is_valid_sqlite_and_admin_download_is_audited(self):
        from pathlib import Path
        backup_dir = Path(self.media_dir) / "backups"
        source_path = Path(self.media_dir) / "source.sqlite3"
        source = sqlite3.connect(source_path)
        source.execute("CREATE TABLE personnel_employeeprofile (id INTEGER PRIMARY KEY)")
        source.execute("INSERT INTO personnel_employeeprofile VALUES (1)")
        source.commit()
        source.close()
        with override_settings(DATABASE_BACKUP_DIR=backup_dir):
            path = create_database_backup(source_name=source_path)
            check = sqlite3.connect(path)
            try:
                self.assertEqual(check.execute("PRAGMA quick_check").fetchone()[0], "ok")
                self.assertIn("personnel_employeeprofile", {row[0] for row in check.execute("SELECT name FROM sqlite_master WHERE type='table'")})
            finally:
                check.close()
            response_path = Path(self.media_dir) / "download.sqlite3"
            shutil.copyfile(path, response_path)
            with patch("personnel.import_views.create_database_backup", return_value=response_path):
                response = self.client.post(reverse("personnel_database_backup"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/vnd.sqlite3")
        self.assertTrue(AuditEvent.objects.filter(action="DATABASE_BACKUP_CREATED").exists())

    def test_database_restore_requires_explicit_confirmation_and_keeps_pre_restore_backup(self):
        from pathlib import Path
        source_path = Path(self.media_dir) / "restore-source.sqlite3"
        target_path = Path(self.media_dir) / "current.sqlite3"
        backup_dir = Path(self.media_dir) / "backup-history"
        for db_path, table, value in ((source_path, "restored_data", "new"), (target_path, "existing_data", "old")):
            db = sqlite3.connect(db_path)
            db.execute(f"CREATE TABLE {table} (value TEXT)")
            db.execute(f"INSERT INTO {table} VALUES (?)", [value])
            db.commit()
            db.close()
        with self.assertRaises(RuntimeError):
            restore_sqlite_file(source_path, target_path, backup_dir, app_stopped=True, confirmed_name="wrong.sqlite3")
        safety_copy = restore_sqlite_file(source_path, target_path, backup_dir,
            app_stopped=True, confirmed_name=target_path.name)
        restored = sqlite3.connect(target_path)
        try:
            self.assertEqual(restored.execute("SELECT value FROM restored_data").fetchone()[0], "new")
        finally:
            restored.close()
        preserved = sqlite3.connect(safety_copy)
        try:
            self.assertEqual(preserved.execute("SELECT value FROM existing_data").fetchone()[0], "old")
        finally:
            preserved.close()

    def test_zip_import_reads_dataset_without_extracting(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("data/employees.csv", "employee_number,first_name\nEMP-5,Asha\n")
        headers, rows, source_table = parse_import_file(io.BytesIO(output.getvalue()), "data.zip")
        self.assertEqual(headers, ["employee_number", "first_name"])
        self.assertEqual(rows[0]["employee_number"], "EMP-5")
        self.assertEqual(source_table, "")

    def test_zip_path_traversal_is_rejected(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            archive.writestr("../employees.csv", "employee_number\nEMP-1\n")
        with self.assertRaises(ValueError):
            parse_import_file(io.BytesIO(output.getvalue()), "unsafe.zip")

    def _latest_import(self):
        from .models import EmployeeImportBatch
        return EmployeeImportBatch.objects.latest("created_at")

    def _upload_and_preview(self, content):
        self.client.post(reverse("personnel_import_list"), {
            "source_file": SimpleUploadedFile("staff.csv", content, content_type="text/csv")
        })
        batch = self._latest_import()
        mapping = {"map_employee_number": "employee_number", "map_first_name": "first_name",
                   "map_last_name": "last_name", "map_department": "department",
                   "map_job_title": "job_title", "map_date_employed": "date_employed"}
        self.client.post(reverse("personnel_import_preview", args=[batch.id]), mapping)
        batch.refresh_from_db()
        return batch

    def _upload_zip_preview(self, batch):
        mapping = {"map_employee_number": "employee_number", "map_first_name": "first_name",
                   "map_last_name": "last_name", "map_department": "department",
                   "map_job_title": "job_title", "map_date_employed": "date_employed"}
        self.client.post(reverse("personnel_import_preview", args=[batch.id]), mapping)
        batch.refresh_from_db()
        return batch
