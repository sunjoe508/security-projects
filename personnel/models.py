from django.conf import settings
from datetime import datetime, timedelta
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone


class EmployeeProfile(models.Model):
    EMPLOYMENT_STATUS = [
        ("active", "Active"),
        ("leave", "On leave"),
        ("terminated", "Terminated"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="employee_profile",
    )
    employee_number = models.CharField(max_length=32, unique=True)
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    department = models.CharField(max_length=100)
    job_title = models.CharField(max_length=120)
    phone = models.CharField(max_length=32, blank=True, validators=[
        RegexValidator(r"^[+0-9() .-]*$", "Enter a valid phone number.")
    ])
    email = models.EmailField(blank=True)
    employment_status = models.CharField(max_length=16, choices=EMPLOYMENT_STATUS, default="active")
    must_change_password = models.BooleanField(default=False)
    date_employed = models.DateField()
    photo = models.ImageField(upload_to="personnel/photos/", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["last_name", "first_name", "employee_number"]
        constraints = [models.UniqueConstraint(Lower("employee_number"), name="employee_number_case_insensitive_unique")]

    def __str__(self):
        return f"{self.employee_number} — {self.first_name} {self.last_name}"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()


class AttendanceRecord(models.Model):
    STATUS_CHOICES = [
        ("present", "Present"),
        ("late", "Late"),
        ("half_day", "Half-day"),
        ("absent", "Absent"),
    ]
    employee = models.ForeignKey(EmployeeProfile, on_delete=models.PROTECT, related_name="attendance_records")
    work_date = models.DateField()
    clock_in = models.DateTimeField(null=True, blank=True)
    clock_out = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="present")
    notes = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-work_date", "employee__employee_number"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "work_date"], name="one_attendance_per_employee_day"),
            models.CheckConstraint(
                condition=(
                    Q(status="absent", clock_in__isnull=True, clock_out__isnull=True)
                    | Q(status__in=["present", "late", "half_day"], clock_in__isnull=False)
                ),
                name="attendance_status_matches_clock_in",
            ),
            models.CheckConstraint(
                condition=Q(clock_out__isnull=True) | Q(clock_in__isnull=False, clock_out__gte=models.F("clock_in")),
                name="attendance_clock_out_after_in",
            ),
        ]

    @property
    def worked_minutes(self):
        if not self.clock_in or not self.clock_out:
            return 0
        return max(0, int((self.clock_out - self.clock_in).total_seconds() // 60))

    @property
    def worked_hours_display(self):
        minutes = self.worked_minutes
        return f"{minutes // 60}h {minutes % 60:02d}m"

    @property
    def is_late(self):
        if not self.clock_in:
            return False
        start = datetime.strptime(settings.PERSONNEL_WORK_START, "%H:%M").time()
        cutoff = (datetime.combine(self.work_date, start) + timedelta(
            minutes=settings.PERSONNEL_LATE_GRACE_MINUTES
        )).time()
        return timezone.localtime(self.clock_in).time().replace(tzinfo=None) > cutoff

    def __str__(self):
        return f"{self.employee.employee_number} — {self.work_date}"


class EmployeeImportBatch(models.Model):
    STATE_CHOICES = [
        ("analyzed", "Ready to map"),
        ("previewed", "Ready to import"),
        ("completed", "Completed"),
        ("failed", "Failed"),
    ]
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    source_file = models.FileField(upload_to="private-imports/employee/", max_length=240)
    original_name = models.CharField(max_length=255)
    source_table = models.CharField(max_length=128, blank=True)
    state = models.CharField(max_length=16, choices=STATE_CHOICES, default="analyzed")
    column_headers = models.JSONField(default=list)
    mapping = models.JSONField(default=dict)
    report = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Employee import: {self.original_name} ({self.get_state_display()})"
