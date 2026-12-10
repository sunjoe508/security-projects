from django.contrib import messages
from django.db import IntegrityError, connections, transaction
from django.http import FileResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from machine.services import audit
from machine.backups import create_database_backup

from .forms import EmployeeImportUploadForm
from .imports import IMPORT_FIELDS, default_column_mapping, parse_import_file, validate_import
from .models import EmployeeImportBatch, EmployeeProfile
from .views import personnel_admin


def database_admin(view):
    from functools import wraps
    from django.contrib.auth.decorators import login_required
    from django.http import HttpResponseForbidden

    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        allowed = request.user.is_superuser or request.user.groups.filter(
            name__in=["Administrator", "Super Administrator"]
        ).exists()
        if not allowed:
            return HttpResponseForbidden("Database imports are restricted to administrators.")
        return view(request, *args, **kwargs)
    return wrapped


@database_admin
def database_backup(request):
    if request.method != "POST":
        return HttpResponseForbidden("Database backups require a POST request.")
    audit(request.user, "DATABASE_BACKUP_REQUESTED", "Database")
    if connections["default"].vendor != "sqlite":
        audit(request.user, "DATABASE_BACKUP_UNSUPPORTED", "Database")
        messages.warning(
            request,
            "This deployment uses PostgreSQL. Create and restore database backups "
            "through the hosting provider's managed database tools.",
        )
        return redirect("personnel_import_list")
    try:
        backup_path = create_database_backup()
    except (OSError, RuntimeError) as exc:
        audit(request.user, "DATABASE_BACKUP_FAILED", "Database", details={"error": str(exc)[:240]})
        messages.error(request, f"Database backup failed: {exc}")
        return redirect("personnel_import_list")
    audit(request.user, "DATABASE_BACKUP_CREATED", "Database", details={"filename": backup_path.name})
    response = FileResponse(backup_path.open("rb"), as_attachment=True, filename=backup_path.name,
                            content_type="application/vnd.sqlite3")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@database_admin
def import_list(request):
    if request.method == "POST":
        form = EmployeeImportUploadForm(request.POST, request.FILES)
        if form.is_valid():
            upload = form.cleaned_data["source_file"]
            try:
                headers, _, source_table = parse_import_file(upload, upload.name)
            except ValueError as exc:
                form.add_error("source_file", str(exc))
            else:
                batch = EmployeeImportBatch.objects.create(
                    uploaded_by=request.user,
                    source_file=upload,
                    original_name=upload.name[:255],
                    source_table=source_table,
                    column_headers=headers,
                    mapping=default_column_mapping(headers),
                )
                audit(request.user, "EMPLOYEE_IMPORT_UPLOADED", "EmployeeImportBatch", batch.id,
                      details={"filename": batch.original_name, "headers": len(headers)})
                messages.success(request, "Upload analyzed. Review the column mapping and preview before importing.")
                return redirect("personnel_import_preview", batch_id=batch.id)
    else:
        form = EmployeeImportUploadForm()
    batches = EmployeeImportBatch.objects.select_related("uploaded_by")[:50]
    return render(request, "personnel/import_list.html", {
        "form": form,
        "batches": batches,
        "sqlite_database": connections["default"].vendor == "sqlite",
    })


def _batch_rows(batch):
    batch.source_file.open("rb")
    try:
        return parse_import_file(batch.source_file, batch.original_name)
    finally:
        batch.source_file.close()


@database_admin
def import_preview(request, batch_id):
    batch = get_object_or_404(EmployeeImportBatch, id=batch_id)
    if batch.state == "completed":
        return render(request, "personnel/import_preview.html", {"batch": batch, "fields": IMPORT_FIELDS, "completed": True})
    if batch.state == "failed":
        return render(request, "personnel/import_preview.html", {"batch": batch, "fields": IMPORT_FIELDS, "failed": True})
    if batch.state == "previewed":
        return render(request, "personnel/import_preview.html", {
            "batch": batch, "fields": IMPORT_FIELDS, "previewed": True,
            "preview_rows": batch.report.get("valid_rows", [])[:8],
            "errors": batch.report.get("errors", []),
            "duplicates": batch.report.get("duplicates", []),
        })
    if request.method == "POST":
        mapping = {key: request.POST.get(f"map_{key}", "") for key in IMPORT_FIELDS}
        invalid = [value for value in mapping.values() if value and value not in batch.column_headers]
        repeated = [value for value in mapping.values() if value and list(mapping.values()).count(value) > 1]
        missing = [key for key, spec in IMPORT_FIELDS.items() if spec["required"] and not mapping[key]]
        if invalid:
            messages.error(request, "Select only columns from the uploaded file.")
        elif repeated:
            messages.error(request, "Map each source column to no more than one employee field.")
        elif missing:
            messages.error(request, "Map all required fields: " + ", ".join(IMPORT_FIELDS[key]["label"] for key in missing))
        else:
            try:
                headers, rows, source_table = _batch_rows(batch)
                report = validate_import(headers, rows, mapping)
            except (OSError, ValueError) as exc:
                batch.state = "failed"
                batch.report = {"fatal_error": str(exc)}
                if batch.source_file:
                    batch.source_file.delete(save=False)
                    batch.source_file = ""
                batch.save(update_fields=["state", "report", "source_file"])
                audit(request.user, "EMPLOYEE_IMPORT_ANALYSIS_FAILED", "EmployeeImportBatch", batch.id)
                messages.error(request, f"The upload could not be analyzed: {exc}")
                return redirect("personnel_import_preview", batch_id=batch.id)
            else:
                batch.mapping = mapping
                batch.source_table = source_table
                batch.report = report
                batch.state = "previewed"
                batch.save(update_fields=["mapping", "report", "state"])
                audit(request.user, "EMPLOYEE_IMPORT_PREVIEWED", "EmployeeImportBatch", batch.id,
                      details={"rows": report["row_count"], "valid": report["valid_count"], "errors": len(report["errors"]), "duplicates": len(report["duplicates"])})
                return redirect("personnel_import_preview", batch_id=batch.id)
    try:
        headers, rows, source_table = _batch_rows(batch)
    except (OSError, ValueError) as exc:
        headers, rows, source_table = batch.column_headers, [], batch.source_table
        messages.error(request, f"The uploaded file could not be read: {exc}")
    return render(request, "personnel/import_preview.html", {
        "batch": batch, "fields": IMPORT_FIELDS, "headers": headers,
        "mapping": batch.mapping or default_column_mapping(headers), "sample_rows": rows[:8],
        "source_table": source_table or batch.source_table,
        "completed": False,
    })


@database_admin
def import_commit(request, batch_id):
    if request.method != "POST":
        return redirect("personnel_import_preview", batch_id=batch_id)
    batch = get_object_or_404(EmployeeImportBatch, id=batch_id, state="previewed")
    mode = request.POST.get("duplicate_mode", "skip")
    if mode not in {"skip", "update", "reject"}:
        messages.error(request, "Choose a valid duplicate handling option.")
        return redirect("personnel_import_preview", batch_id=batch.id)
    try:
        headers, rows, _ = _batch_rows(batch)
        report = validate_import(headers, rows, batch.mapping)
        summary = {"created": 0, "updated": 0, "skipped": 0, "rejected": 0,
                   "invalid": len(report["errors"]), "total": report["row_count"]}
        with transaction.atomic():
            for item in report["valid_rows"]:
                item.pop("__row__", None)
                existing = EmployeeProfile.objects.filter(employee_number__iexact=item["employee_number"]).first()
                if existing:
                    if mode == "skip":
                        summary["skipped"] += 1
                        continue
                    if mode == "reject":
                        summary["rejected"] += 1
                        continue
                    existing.employee_number = item["employee_number"]
                    for field in ("first_name", "last_name", "department", "job_title", "date_employed", "phone", "email", "employment_status"):
                        setattr(existing, field, item[field])
                    existing.save(update_fields=["employee_number", "first_name", "last_name", "department", "job_title", "date_employed", "phone", "email", "employment_status", "updated_at"])
                    summary["updated"] += 1
                else:
                    EmployeeProfile.objects.create(**item)
                    summary["created"] += 1
            summary["duplicate_policy"] = mode
            summary["errors"] = report["errors"]
            batch.state = "completed"
            batch.report = summary
            batch.completed_at = timezone.now()
            batch.save(update_fields=["state", "report", "completed_at"])
            audit(request.user, "EMPLOYEE_IMPORT_COMPLETED", "EmployeeImportBatch", batch.id,
                  details={key: value for key, value in summary.items() if key != "errors"})
    except (OSError, ValueError, IntegrityError) as exc:
        batch.state = "failed"
        batch.report = {"fatal_error": "Import was rolled back: " + str(exc)}
        if batch.source_file:
            batch.source_file.delete(save=False)
            batch.source_file = ""
        batch.save(update_fields=["state", "report", "source_file"])
        audit(request.user, "EMPLOYEE_IMPORT_FAILED", "EmployeeImportBatch", batch.id,
              details={"error": str(exc)[:240]})
        messages.error(request, "Import failed and database changes were rolled back. " + str(exc))
        return redirect("personnel_import_list")
    batch.source_file.delete(save=False)
    batch.source_file = ""
    batch.save(update_fields=["source_file"])
    messages.success(request, f"Import completed: {summary['created']} created, {summary['updated']} updated, {summary['skipped']} skipped, {summary['rejected']} rejected, {summary['invalid']} invalid.")
    return redirect("personnel_import_list")


@database_admin
def import_cancel(request, batch_id):
    if request.method != "POST":
        return redirect("personnel_import_list")
    batch = get_object_or_404(EmployeeImportBatch, id=batch_id)
    if batch.state in {"analyzed", "previewed"}:
        if batch.source_file:
            batch.source_file.delete(save=False)
            batch.source_file = ""
        batch.state = "failed"
        batch.report = {"fatal_error": "Cancelled by administrator; staged upload removed."}
        batch.save(update_fields=["source_file", "state", "report"])
        audit(request.user, "EMPLOYEE_IMPORT_CANCELLED", "EmployeeImportBatch", batch.id)
        messages.success(request, "The staged import was cancelled and its upload was removed.")
    return redirect("personnel_import_list")
