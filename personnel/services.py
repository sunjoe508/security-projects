from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from machine.services import audit

from .models import AttendanceRecord


def attendance_policy():
    start = time.fromisoformat(settings.PERSONNEL_WORK_START)
    return start, int(settings.PERSONNEL_LATE_GRACE_MINUTES), int(settings.PERSONNEL_MIN_HALF_DAY_MINUTES)


def clock_in(employee, actor):
    now = timezone.now()
    today = timezone.localdate(now)
    start, grace, _ = attendance_policy()
    local_clock = timezone.localtime(now).time().replace(tzinfo=None)
    late_cutoff = (datetime.combine(today, start) + timedelta(minutes=grace)).time()
    status = "late" if local_clock > late_cutoff else "present"
    with transaction.atomic():
        try:
            record = AttendanceRecord.objects.create(
                employee=employee, work_date=today, clock_in=now, status=status,
            )
        except IntegrityError as exc:
            raise ValueError("You already have an attendance record today. You cannot clock in again.") from exc
        audit(actor, "ATTENDANCE_CLOCKED_IN", "AttendanceRecord", record.id, details={"status": status})
    return record


def clock_out(employee, actor):
    now = timezone.now()
    today = timezone.localdate(now)
    _, _, minimum_half_day = attendance_policy()
    with transaction.atomic():
        record = AttendanceRecord.objects.select_for_update().filter(
            employee=employee, work_date=today, clock_out__isnull=True, clock_in__isnull=False,
        ).first()
        if record is None:
            raise ValueError("There is no open clock-in for today.")
        minutes = max(0, int((now - record.clock_in).total_seconds() // 60))
        status = "half_day" if minutes < minimum_half_day else record.status
        changed = AttendanceRecord.objects.filter(pk=record.pk, clock_out__isnull=True).update(
            clock_out=now, status=status,
        )
        if not changed:
            raise ValueError("This attendance record has already been clocked out.")
        record.refresh_from_db()
        audit(actor, "ATTENDANCE_CLOCKED_OUT", "AttendanceRecord", record.id,
              details={"status": status, "worked_minutes": record.worked_minutes})
    return record
