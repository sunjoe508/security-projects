import csv
import io
import os
import sqlite3
import tempfile
import zipfile
import stat
from datetime import date, datetime
from pathlib import PurePosixPath
from pathlib import Path

from django.core.validators import validate_email
from django.core.exceptions import ValidationError

from .models import EmployeeProfile

IMPORT_FIELDS = {
    "employee_number": {"required": True, "label": "Employee identification number"},
    "first_name": {"required": True, "label": "First name"},
    "last_name": {"required": True, "label": "Last name"},
    "department": {"required": True, "label": "Department"},
    "job_title": {"required": True, "label": "Job title"},
    "date_employed": {"required": True, "label": "Date employed"},
    "phone": {"required": False, "label": "Phone"},
    "email": {"required": False, "label": "Email"},
    "employment_status": {"required": False, "label": "Employment status"},
}
STATUS_VALUES = {value for value, _ in EmployeeProfile.EMPLOYMENT_STATUS}


def _parse_table(filename, raw):
    suffix = filename.lower().rsplit(".", 1)[-1]
    if suffix in {"db", "sqlite", "sqlite3"}:
        return _parse_sqlite(raw)
    if suffix == "csv":
        try:
            content = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("CSV files must use UTF-8 encoding.") from exc
        reader = csv.reader(io.StringIO(content))
        try:
            headers = [str(value).strip() for value in next(reader)]
        except StopIteration:
            raise ValueError("The CSV file is empty.")
        data = []
        for row in reader:
            if len(data) >= 10000:
                raise ValueError("The dataset may not have more than 10,000 data rows.")
            data.append(row)
    elif suffix == "xlsx":
        from openpyxl import load_workbook
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as xlsx_archive:
                members = xlsx_archive.infolist()
                total_uncompressed = sum(item.file_size for item in members)
                if len(members) > 200 or total_uncompressed > 80 * 1024 * 1024:
                    raise ValueError("The XLSX workbook exceeds the safe package size limits.")
                if any(item.compress_size and item.file_size / item.compress_size > 200 for item in members):
                    raise ValueError("The XLSX workbook has an unsafe compression ratio.")
                if any(item.filename.startswith("xl/externalLinks/") for item in members):
                    raise ValueError("External workbook links are not allowed.")
            workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            sheet = workbook.active
            if sheet.max_column and sheet.max_column > 100:
                raise ValueError("The dataset may not have more than 100 columns.")
            if sheet.max_row and sheet.max_row > 10001:
                raise ValueError("The dataset may not have more than 10,000 data rows.")
            if sheet.max_row and sheet.max_column and sheet.max_row * sheet.max_column > 300000:
                raise ValueError("The XLSX worksheet exceeds the safe cell limit.")
            rows = []
            for row_number, row in enumerate(sheet.iter_rows(values_only=True)):
                if row_number > 10000:
                    raise ValueError("The dataset may not have more than 10,000 data rows.")
                rows.append(row)
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("The XLSX workbook could not be read.") from exc
        finally:
            if "workbook" in locals():
                workbook.close()
        if not rows:
            raise ValueError("The XLSX worksheet is empty.")
        headers = [str(value).strip() if value is not None else "" for value in rows[0]]
        data = [list(row) for row in rows[1:]]
    else:
        raise ValueError("This archive entry is not a supported CSV or XLSX file.")
    while headers and not headers[-1]:
        headers.pop()
    if not headers or any(not header for header in headers):
        raise ValueError("Every import column must have a header.")
    if len(set(header.casefold() for header in headers)) != len(headers):
        raise ValueError("Column headers must be unique, ignoring letter case.")
    if len(headers) > 100:
        raise ValueError("The dataset may not have more than 100 columns.")
    if len(data) > 10000:
        raise ValueError("The dataset may not have more than 10,000 data rows.")
    normalized_rows = []
    for row in data:
        row = list(row[:len(headers)]) + [None] * max(0, len(headers) - len(row))
        normalized_rows.append(dict(zip(headers, row)))
    return headers, normalized_rows, ""


def parse_import_file(file_obj, original_name):
    file_obj.seek(0)
    raw = file_obj.read(20 * 1024 * 1024 + 1)
    if len(raw) > 20 * 1024 * 1024:
        raise ValueError("Import file exceeds the 20 MB size limit.")
    suffix = original_name.lower().rsplit(".", 1)[-1]
    if suffix != "zip":
        if suffix in {"db", "sqlite", "sqlite3"}:
            return _parse_sqlite(raw)
        return _parse_table(original_name, raw)
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise ValueError("The uploaded ZIP archive is invalid.") from exc
    with archive:
        entries = [item for item in archive.infolist() if not item.is_dir()]
        if len(entries) > 20:
            raise ValueError("ZIP archives may contain at most 20 files.")
        candidates = []
        total_size = 0
        for item in entries:
            path = PurePosixPath(item.filename)
            mode = (item.external_attr >> 16) & 0xFFFF
            if path.is_absolute() or ".." in path.parts or "\\" in item.filename or item.flag_bits & 0x1 or stat.S_ISLNK(mode):
                raise ValueError("ZIP paths and encrypted entries are not allowed.")
            total_size += item.file_size
            if item.file_size > 25 * 1024 * 1024 or (item.compress_size and item.file_size / item.compress_size > 200):
                raise ValueError("A ZIP entry exceeds the safe decompression limits.")
            if path.suffix.lower() in {".csv", ".xlsx", ".db", ".sqlite", ".sqlite3"}:
                candidates.append(item)
        if total_size > 40 * 1024 * 1024:
            raise ValueError("The uncompressed ZIP contents exceed 40 MB.")
        if len(candidates) != 1:
            raise ValueError("ZIP archives must contain exactly one CSV or XLSX data file.")
        item = candidates[0]
        try:
            table = archive.read(item)
        except (RuntimeError, zipfile.BadZipFile) as exc:
            raise ValueError("The import file inside the ZIP could not be read.") from exc
        return _parse_table(item.filename, table)


def _parse_sqlite(raw):
    if not raw.startswith(b"SQLite format 3\x00"):
        raise ValueError("The uploaded file is not a valid SQLite database.")
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(prefix="machine-import-", suffix=".sqlite3", delete=False) as temporary:
            temporary.write(raw)
            temporary_path = temporary.name
        source_uri = Path(temporary_path).as_uri() + "?mode=ro&immutable=1"
        database = sqlite3.connect(source_uri, uri=True, timeout=5)
        try:
            result = database.execute("PRAGMA quick_check").fetchone()
            if not result or result[0] != "ok":
                raise ValueError("SQLite integrity check failed for the uploaded database.")
            table_names = [row[0] for row in database.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )]
            candidates = []
            for table_name in table_names:
                definition = database.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", [table_name]
                ).fetchone()
                if not definition or "VIRTUAL TABLE" in (definition[0] or "").upper():
                    continue
                quoted = '"' + table_name.replace('"', '""') + '"'
                columns = [row[1] for row in database.execute(f"PRAGMA table_info({quoted})")]
                if not columns or len(columns) > 100:
                    continue
                mapping = default_column_mapping(columns)
                required = ("employee_number", "first_name", "last_name", "department", "job_title", "date_employed")
                if all(mapping.get(field) for field in required):
                    candidates.append((table_name, columns))
            if not candidates:
                raise ValueError("No table with the required employee fields was found in this SQLite file.")
            preferred = [candidate for candidate in candidates if candidate[0].casefold() in {
                "employee", "employees", "staff", "personnel_employeeprofile"
            }]
            if len(preferred) == 1:
                table_name, headers = preferred[0]
            elif len(candidates) == 1:
                table_name, headers = candidates[0]
            else:
                raise ValueError("The SQLite file contains multiple employee tables. Export the intended table as CSV to choose it explicitly.")
            quoted = '"' + table_name.replace('"', '""') + '"'
            cursor = database.execute(f"SELECT * FROM {quoted} LIMIT 10001")
            values = cursor.fetchall()
            if len(values) > 10000:
                raise ValueError("The dataset may not have more than 10,000 data rows.")
            return headers, [dict(zip(headers, row)) for row in values], table_name
        finally:
            database.close()
    except sqlite3.DatabaseError as exc:
        raise ValueError("The SQLite file is malformed or unreadable.") from exc
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.unlink(temporary_path)


def default_column_mapping(headers):
    aliases = {
        "employee_number": {"employee number", "employee id", "employee no", "staff id", "id"},
        "first_name": {"first name", "given name", "firstname"},
        "last_name": {"last name", "family name", "surname", "lastname"},
        "department": {"department", "division", "unit"},
        "job_title": {"job title", "designation", "position", "title"},
        "date_employed": {"date employed", "date of employment", "hire date", "employment date"},
        "phone": {"phone", "phone number", "mobile"},
        "email": {"email", "email address"},
        "employment_status": {"employment status", "status"},
    }
    import re
    normalized = {re.sub(r"[_-]+", " ", header.casefold()).strip(): header for header in headers}
    return {key: next((normalized[name] for name in names if name in normalized), "") for key, names in aliases.items()}


def _as_text(value):
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return str(value).strip()


def _parse_employment_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _as_text(value)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError("Use YYYY-MM-DD or DD/MM/YYYY for date employed.")


def validate_import(headers, rows, mapping):
    errors = []
    missing = [key for key, spec in IMPORT_FIELDS.items() if spec["required"] and mapping.get(key) not in headers]
    if missing:
        return {"row_count": len(rows), "valid_rows": [], "errors": [{"row": 1, "message": "Map the required fields: " + ", ".join(IMPORT_FIELDS[k]["label"] for k in missing)}], "duplicates": [], "valid_count": 0}
    existing = {number.casefold() for number in EmployeeProfile.objects.values_list("employee_number", flat=True)}
    seen = set()
    valid_rows, duplicates = [], []
    for index, source in enumerate(rows, start=2):
        row = {key: _as_text(source.get(mapping.get(key, ""))) for key in IMPORT_FIELDS}
        row_errors = []
        row["employee_number"] = row["employee_number"].strip()
        identifier = row["employee_number"].casefold()
        if not row["employee_number"]:
            row_errors.append("Employee number is required.")
        elif identifier in seen:
            row_errors.append("Duplicate employee number within this file.")
        seen.add(identifier)
        for field in ("first_name", "last_name", "department", "job_title"):
            if not row[field]:
                row_errors.append(f"{IMPORT_FIELDS[field]['label']} is required.")
        try:
            row["date_employed"] = _parse_employment_date(source.get(mapping.get("date_employed", ""))).isoformat()
        except ValueError as exc:
            row_errors.append(str(exc))
        if row["email"]:
            try:
                validate_email(row["email"])
            except ValidationError:
                row_errors.append("Email address is invalid.")
        limits = {"employee_number": 32, "first_name": 80, "last_name": 80, "department": 100,
                  "job_title": 120, "phone": 32, "email": 254}
        for field, maximum in limits.items():
            if len(row[field]) > maximum:
                row_errors.append(f"{IMPORT_FIELDS[field]['label']} must be {maximum} characters or fewer.")
        if row["phone"] and not all(char in "+0123456789() .-" for char in row["phone"]):
            row_errors.append("Phone number contains unsupported characters.")
        row["employment_status"] = (row["employment_status"] or "active").lower()
        if row["employment_status"] not in STATUS_VALUES:
            row_errors.append("Employment status must be active, leave, or terminated.")
        if identifier in existing:
            duplicates.append({"row": index, "employee_number": row["employee_number"]})
        row["__row__"] = index
        if row_errors:
            errors.append({"row": index, "message": " ".join(row_errors)})
        else:
            valid_rows.append(row)
    return {"row_count": len(rows), "valid_rows": valid_rows, "errors": errors[:500],
            "duplicates": duplicates, "valid_count": len(valid_rows)}
