import csv
import secrets
from datetime import date, datetime, timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date

from machine.models import AuditEvent
from machine.services import audit

from .forms import AttendanceCorrectionForm, EmployeeProfileForm
from .models import AttendanceRecord, EmployeeProfile
from .services import attendance_policy, clock_in as do_clock_in, clock_out as do_clock_out


def personnel_admin(view):
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_superuser:
            return HttpResponseForbidden("You do not have permission to manage personnel.")
        return view(request, *args, **kwargs)
    return wrapped


def get_employee(request):
    try:
        employee = request.user.employee_profile
    except EmployeeProfile.DoesNotExist:
        return None
    return employee if employee.employment_status != "terminated" else None


def can_view_employee(request, employee):
    return (
        request.user.is_superuser
        or (employee.employment_status != "terminated" and employee.user_id == request.user.id)
    )


@login_required
def portal_home(request):
    if request.user.is_superuser:
        return redirect("personnel_dashboard")
    if get_employee(request):
        return redirect("personnel_my_attendance")
    return HttpResponseForbidden("Your account is not linked to an employee profile.")


def delete_stored_photo(storage, name):
    if name:
        storage.delete(name)


@personnel_admin
def dashboard(request):
    now = timezone.now()
    today = timezone.localdate(now)
    active = EmployeeProfile.objects.filter(employment_status="active")
    todays = AttendanceRecord.objects.filter(
        work_date=today, clock_in__isnull=False, employee__employment_status="active"
    )
    present_ids = todays.values_list("employee_id", flat=True)
    recent = AttendanceRecord.objects.filter(work_date=today, clock_in__isnull=False).select_related("employee").order_by("-clock_in")[:8]
    trend_start = today - timedelta(days=6)
    trend_rows = AttendanceRecord.objects.filter(work_date__gte=trend_start, work_date__lte=today, clock_in__isnull=False).values("work_date").annotate(total=Count("id"))
    trend_map = {row["work_date"]: row["total"] for row in trend_rows}
    trend = [{"date": trend_start + timedelta(days=i), "count": trend_map.get(trend_start + timedelta(days=i), 0)} for i in range(7)]
    maximum = max((item["count"] for item in trend), default=0) or 1
    for item in trend:
        item["width"] = round(100 * item["count"] / maximum)
    total = active.count()
    present = todays.count()
    work_start, grace, _ = attendance_policy()
    late_cutoff = (datetime.combine(today, work_start) + timedelta(minutes=grace)).time()
    late_today = sum(1 for clock_in in todays.values_list("clock_in", flat=True)
                     if timezone.localtime(clock_in).time().replace(tzinfo=None) > late_cutoff)
    local_now = timezone.localtime(now).time().replace(tzinfo=None)
    absent_today = max(0, total - active.filter(id__in=present_ids).count()) if local_now > late_cutoff else 0
    context = {
        "total_employees": total,
        "present_today": present,
        "absent_today": absent_today,
        "clocked_in": todays.filter(clock_out__isnull=True).count(),
        "late_today": late_today,
        "attendance_percent": round((present / total) * 100) if total else 0,
        "recent_clockins": recent,
        "recent_employees": EmployeeProfile.objects.order_by("-created_at")[:6],
        "trend": trend,
        "today": today,
    }
    audit(request.user, "PERSONNEL_DASHBOARD_VIEWED", "EmployeeProfile")
    return render(request, "personnel/dashboard.html", context)


@personnel_admin
def employee_list(request):
    query = request.GET.get("q", "").strip()
    employees = EmployeeProfile.objects.all()
    if query:
        employees = employees.filter(
            Q(employee_number__icontains=query) | Q(first_name__icontains=query)
            | Q(last_name__icontains=query) | Q(department__icontains=query)
            | Q(job_title__icontains=query)
        )
    status = request.GET.get("status", "")
    if status in {choice[0] for choice in EmployeeProfile.EMPLOYMENT_STATUS}:
        employees = employees.filter(employment_status=status)
    audit(request.user, "EMPLOYEE_DIRECTORY_VIEWED", "EmployeeProfile", details={"search_used": bool(query)})
    return render(request, "personnel/employee_list.html", {"employees": employees[:250], "query": query, "status": status})


@personnel_admin
def employee_create(request):
    if request.method == "POST":
        form = EmployeeProfileForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                with transaction.atomic():
                    employee = form.save()
                    audit(request.user, "EMPLOYEE_CREATED", "EmployeeProfile", employee.id,
                          details={"employee_number": employee.employee_number})
            except IntegrityError:
                form.add_error("employee_number", "An employee with this identification number already exists.")
                if form.instance.photo:
                    form.instance.photo.storage.delete(form.instance.photo.name)
            else:
                messages.success(request, f"Employee {employee.employee_number} was created.")
                return redirect("personnel_employee_detail", employee_id=employee.id)
    else:
        form = EmployeeProfileForm()
    return render(request, "personnel/employee_form.html", {"form": form, "title": "Register employee"})


@login_required
def employee_detail(request, employee_id):
    employee = get_object_or_404(EmployeeProfile, id=employee_id)
    if not can_view_employee(request, employee):
        return HttpResponseForbidden("You may only view your own employee profile.")
    records = employee.attendance_records.order_by("-work_date")[:30]
    return render(request, "personnel/employee_detail.html", {"employee": employee, "records": records})


@personnel_admin
def employee_edit(request, employee_id):
    employee = get_object_or_404(EmployeeProfile, id=employee_id)
    if request.method == "POST":
        form = EmployeeProfileForm(request.POST, request.FILES, instance=employee)
        if form.is_valid():
            old_photo = employee.photo
            old_photo_name = old_photo.name if old_photo else ""
            old_photo_storage = old_photo.storage if old_photo_name else None
            try:
                with transaction.atomic():
                    updated = form.save()
                    audit(request.user, "EMPLOYEE_UPDATED", "EmployeeProfile", updated.id,
                          details={"employee_number": updated.employee_number, "changed_fields": list(form.changed_data)})
                    if old_photo_name and old_photo_name != (updated.photo.name if updated.photo else ""):
                        transaction.on_commit(lambda: delete_stored_photo(old_photo_storage, old_photo_name))
            except IntegrityError:
                form.add_error("employee_number", "An employee with this identification number already exists.")
                if form.instance.photo and form.instance.photo.name != old_photo_name:
                    form.instance.photo.storage.delete(form.instance.photo.name)
            else:
                messages.success(request, f"Employee {updated.employee_number} was updated.")
                return redirect("personnel_employee_detail", employee_id=updated.id)
    else:
        form = EmployeeProfileForm(instance=employee)
    return render(request, "personnel/employee_form.html", {"form": form, "title": f"Edit {employee.full_name}", "employee": employee})


@personnel_admin
def employee_passwords(request):
    employees = EmployeeProfile.objects.filter(
        employment_status="active", user__isnull=False, user__is_superuser=False,
    ).select_related("user")
    temporary_password = None
    selected_employee = None
    error = None
    if request.method == "POST":
        employee_id = request.POST.get("employee")
        selected_employee = employees.filter(id=employee_id).first() if employee_id and employee_id.isdigit() else None
        if selected_employee is None:
            error = "Choose an employee account before generating a password."
        else:
            temporary_password = secrets.token_urlsafe(15)
            with transaction.atomic():
                selected_employee.user.set_password(temporary_password)
                selected_employee.user.save(update_fields=["password"])
                selected_employee.must_change_password = True
                selected_employee.save(update_fields=["must_change_password", "updated_at"])
                audit(request.user, "EMPLOYEE_PASSWORD_RESET", "EmployeeProfile", selected_employee.id,
                      details={"employee_number": selected_employee.employee_number,
                               "username": selected_employee.user.get_username()})
    response = render(request, "personnel/employee_passwords.html", {
        "employees": employees, "selected_employee": selected_employee,
        "temporary_password": temporary_password, "error": error,
    })
    response["Cache-Control"] = "private, no-store, max-age=0"
    response["Pragma"] = "no-cache"
    response["Referrer-Policy"] = "no-referrer"
    return response


@login_required
def employee_password_change(request):
    if request.user.is_superuser:
        return redirect("personnel_dashboard")
    employee = get_employee(request)
    if employee is None:
        return HttpResponseForbidden("Your account is not linked to an employee profile.")
    form = PasswordChangeForm(user=request.user, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = form.save()
            employee.must_change_password = False
            employee.save(update_fields=["must_change_password", "updated_at"])
        update_session_auth_hash(request, user)
        messages.success(request, "Your password has been changed.")
        return redirect("personnel_my_attendance")
    return render(request, "registration/password_change_form.html", {"form": form})


@login_required
def employee_photo(request, employee_id):
    employee = get_object_or_404(EmployeeProfile, id=employee_id)
    if not can_view_employee(request, employee):
        return HttpResponseForbidden("You may not view this photo.")
    if not employee.photo:
        raise Http404("No photo is available.")
    try:
        image = employee.photo.open("rb")
    except OSError as exc:
        raise Http404("Photo is unavailable.") from exc
    suffix = employee.photo.name.rsplit(".", 1)[-1].lower()
    content_type = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(suffix, "application/octet-stream")
    response = FileResponse(image, content_type=content_type)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
def my_attendance(request):
    employee = get_employee(request)
    if employee is None:
        if request.user.is_superuser:
            return redirect("personnel_dashboard")
        return HttpResponseForbidden("Your account is not linked to an employee profile.")
    today = timezone.localdate()
    today_record = AttendanceRecord.objects.filter(employee=employee, work_date=today).first()
    history = employee.attendance_records.order_by("-work_date")[:60]
    return render(request, "personnel/my_attendance.html", {"employee": employee, "today_record": today_record, "history": history, "today": today})


@login_required
def attendance_clock(request, action):
    if request.method != "POST":
        return HttpResponseForbidden("Attendance actions require a POST request.")
    if action not in {"in", "out"}:
        raise Http404("Unknown attendance action.")
    employee = get_employee(request)
    if employee is None or employee.employment_status != "active":
        return HttpResponseForbidden("An active employee profile is required to clock attendance.")
    try:
        record = do_clock_in(employee, request.user) if action == "in" else do_clock_out(employee, request.user)
        messages.success(request, f"Clock {action.upper()} recorded at {timezone.localtime(record.clock_in if action == 'in' else record.clock_out):%H:%M}.")
    except ValueError as exc:
        messages.error(request, str(exc))
    return redirect("personnel_my_attendance")


@personnel_admin
def attendance_list(request):
    records = AttendanceRecord.objects.select_related("employee")
    employee_id = request.GET.get("employee", "")
    department = request.GET.get("department", "").strip()
    selected_date = parse_date(request.GET.get("date", ""))
    month = request.GET.get("month", "")
    if employee_id.isdigit():
        records = records.filter(employee_id=employee_id)
    else:
        employee_id = ""
    if department:
        records = records.filter(employee__department__iexact=department)
    if selected_date:
        records = records.filter(work_date=selected_date)
    elif len(month) == 7 and month[4] == "-":
        try:
            year, month_number = map(int, month.split("-"))
            records = records.filter(work_date__year=year, work_date__month=month_number)
        except ValueError:
            month = ""
    departments = EmployeeProfile.objects.order_by("department").values_list("department", flat=True).distinct()
    employees = EmployeeProfile.objects.order_by("employee_number")
    return render(request, "personnel/attendance_list.html", {
        "records": records[:500], "employees": employees, "departments": departments,
        "selected_employee": employee_id, "selected_department": department,
        "selected_date": selected_date, "month": month,
    })


@personnel_admin
def attendance_edit(request, record_id=None):
    record = get_object_or_404(AttendanceRecord, id=record_id) if record_id else None
    before = None
    if record:
        before = {"employee_id": record.employee_id, "work_date": str(record.work_date),
                  "clock_in": record.clock_in.isoformat() if record.clock_in else None,
                  "clock_out": record.clock_out.isoformat() if record.clock_out else None, "status": record.status}
    if request.method == "POST":
        form = AttendanceCorrectionForm(request.POST, instance=record)
        if form.is_valid():
            try:
                with transaction.atomic():
                    updated = form.save()
                    audit(request.user, "ATTENDANCE_CORRECTED", "AttendanceRecord", updated.id,
                          details={"before": before, "after": {"employee_id": updated.employee_id,
                          "work_date": str(updated.work_date), "clock_in": updated.clock_in.isoformat() if updated.clock_in else None,
                          "clock_out": updated.clock_out.isoformat() if updated.clock_out else None, "status": updated.status}})
            except IntegrityError:
                form.add_error(None, "An attendance record already exists for this employee and date.")
            else:
                messages.success(request, "Attendance record saved with an audit entry.")
                return redirect("personnel_attendance_list")
    else:
        form = AttendanceCorrectionForm(instance=record)
    return render(request, "personnel/attendance_form.html", {"form": form, "title": "Correct attendance" if record else "Add attendance record"})


@personnel_admin
def attendance_report(request):
    records = AttendanceRecord.objects.select_related("employee").order_by("work_date", "employee__employee_number")
    start = parse_date(request.GET.get("start", ""))
    end = parse_date(request.GET.get("end", ""))
    employee_id = request.GET.get("employee", "")
    department = request.GET.get("department", "").strip()
    if start:
        records = records.filter(work_date__gte=start)
    if end:
        records = records.filter(work_date__lte=end)
    if employee_id.isdigit():
        records = records.filter(employee_id=employee_id)
    else:
        employee_id = ""
    if department:
        records = records.filter(employee__department__iexact=department)
    late_only = request.GET.get("late") == "1"
    if late_only:
        records = [record for record in records if record.is_late]
    export_format = request.GET.get("format")
    if export_format in {"csv", "xlsx", "pdf"}:
        columns = ["Employee number", "Employee name", "Department", "Date", "Clock in", "Clock out", "Hours", "Late arrival", "Status", "Notes"]
        rows = [[r.employee.employee_number, r.employee.full_name, r.employee.department, r.work_date,
                 timezone.localtime(r.clock_in).strftime("%H:%M") if r.clock_in else "",
                 timezone.localtime(r.clock_out).strftime("%H:%M") if r.clock_out else "",
                 r.worked_hours_display, "Yes" if r.is_late else "No", r.get_status_display(), r.notes] for r in records]
        def safe_cell(value):
            if isinstance(value, str) and value.lstrip()[:1] in {"=", "+", "-", "@"}:
                return "'" + value
            return value
        rows = [[safe_cell(value) for value in row] for row in rows]
        audit(request.user, "ATTENDANCE_REPORT_EXPORTED", "AttendanceRecord", details={"format": export_format})
        if export_format == "csv":
            response = HttpResponse(content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = 'attachment; filename="attendance-report.csv"'
            writer = csv.writer(response)
            writer.writerow(columns)
            writer.writerows(rows)
            return response
        if export_format == "pdf":
            from io import BytesIO
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import landscape, A4
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.lib.units import mm
            from reportlab.lib.styles import ParagraphStyle
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
            output = BytesIO()
            document = SimpleDocTemplate(output, pagesize=landscape(A4), rightMargin=10 * mm,
                                         leftMargin=10 * mm, topMargin=12 * mm, bottomMargin=12 * mm)
            styles = getSampleStyleSheet()
            from html import escape
            header_style = ParagraphStyle("AttendanceHeader", parent=styles["BodyText"], textColor=colors.white)
            table_data = [[Paragraph(escape(str(cell)), header_style) for cell in columns]]
            table_data.extend([[Paragraph(escape(str(cell)), styles["BodyText"]) for cell in row] for row in rows])
            table = Table(table_data, repeatRows=1)
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#101b33")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), .25, colors.HexColor("#d0d5dd")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f6f9")]),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]))
            document.build([Paragraph("Attendance report", styles["Title"]), table])
            response = HttpResponse(output.getvalue(), content_type="application/pdf")
            response["Content-Disposition"] = 'attachment; filename="attendance-report.pdf"'
            return response
        from openpyxl import Workbook
        from openpyxl.styles import Font
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Attendance"
        sheet.append(columns)
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for row in rows:
            sheet.append([value.isoformat() if isinstance(value, date) else value for value in row])
        for column in sheet.columns:
            sheet.column_dimensions[column[0].column_letter].width = min(max(max(len(str(c.value or "")) for c in column) + 2, 12), 35)
        from io import BytesIO
        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        response = HttpResponse(output.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = 'attachment; filename="attendance-report.xlsx"'
        return response
    departments = EmployeeProfile.objects.order_by("department").values_list("department", flat=True).distinct()
    employees = EmployeeProfile.objects.order_by("employee_number")
    today = timezone.localdate()
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1)
    total_records = len(records) if isinstance(records, list) else records.count()
    total_worked_minutes = sum(record.worked_minutes for record in records)
    return render(request, "personnel/attendance_report.html", {"records": records[:500], "start": start, "end": end,
        "selected_employee": employee_id, "selected_department": department, "employees": employees, "departments": departments,
        "late_only": late_only, "total_records": total_records,
        "total_worked_minutes": total_worked_minutes,
        "total_worked_hours": f"{total_worked_minutes // 60}h {total_worked_minutes % 60:02d}m",
        "today": today, "week_start": week_start, "month_start": month_start})
