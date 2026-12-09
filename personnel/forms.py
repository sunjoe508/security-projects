from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from .models import AttendanceRecord, EmployeeProfile


class EmployeeProfileForm(forms.ModelForm):
    class Meta:
        model = EmployeeProfile
        fields = [
            "user", "employee_number", "first_name", "last_name", "department",
            "job_title", "phone", "email", "employment_status", "date_employed", "photo",
        ]
        widgets = {"date_employed": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        User = get_user_model()
        available = User.objects.filter(employee_profile__isnull=True)
        if self.instance and self.instance.pk and self.instance.user_id:
            available = User.objects.filter(pk=self.instance.user_id) | available
        self.fields["user"].queryset = available.order_by("username").distinct()
        self.fields["user"].required = False
        self.fields["photo"].required = False
        self.fields["photo"].help_text = "JPG, PNG, or WebP; maximum 5 MB. Images are resized before storage."

    def clean_employee_number(self):
        value = self.cleaned_data["employee_number"].strip()
        duplicates = EmployeeProfile.objects.filter(employee_number__iexact=value)
        if self.instance and self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise ValidationError("An employee with this identification number already exists.")
        return value

    def clean_photo(self):
        image = self.cleaned_data.get("photo")
        if not image or not getattr(image, "file", None) or getattr(image, "_committed", False):
            return image
        if image.size > 5 * 1024 * 1024:
            raise ValidationError("Image must be 5 MB or smaller.")
        try:
            from PIL import Image, ImageOps
            image.file.seek(0)
            with Image.open(image.file) as source:
                if source.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValidationError("Upload a JPG, PNG, or WebP image.")
                if source.width > 8000 or source.height > 8000:
                    raise ValidationError("Image dimensions must not exceed 8000 by 8000 pixels.")
                source.verify()
            image.file.seek(0)
            with Image.open(image.file) as source:
                normalized = ImageOps.exif_transpose(source)
                normalized.thumbnail((512, 512))
                image_format = source.format
                if image_format == "JPEG":
                    normalized = normalized.convert("RGB")
                from io import BytesIO
                output = BytesIO()
                normalized.save(output, format=image_format, optimize=True, quality=85)
                output.seek(0)
            from django.core.files.base import ContentFile
            ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}[image_format]
            return ContentFile(output.read(), name=f"{image.name.rsplit('.', 1)[0]}{ext}")
        except ValidationError:
            raise
        except Exception as exc:
            raise ValidationError("The uploaded file is not a valid supported image.") from exc


class AttendanceCorrectionForm(forms.ModelForm):
    class Meta:
        model = AttendanceRecord
        fields = ["employee", "work_date", "clock_in", "clock_out", "status", "notes"]
        widgets = {
            "work_date": forms.DateInput(attrs={"type": "date"}),
            "clock_in": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "clock_out": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = EmployeeProfile.objects.order_by("employee_number")

    def clean(self):
        cleaned = super().clean()
        clock_in, clock_out = cleaned.get("clock_in"), cleaned.get("clock_out")
        status = cleaned.get("status")
        if clock_out and not clock_in:
            self.add_error("clock_out", "A clock-out time requires a clock-in time.")
        if clock_in and clock_out and clock_out <= clock_in:
            self.add_error("clock_out", "Clock-out must be later than clock-in.")
        if status == "absent" and (clock_in or clock_out):
            self.add_error("status", "An absent record cannot have clock-in or clock-out times.")
        elif status != "absent" and not clock_in:
            self.add_error("clock_in", "A clock-in time is required for this attendance status.")
        return cleaned


class EmployeeImportUploadForm(forms.Form):
    source_file = forms.FileField(label="Employee dataset (CSV, XLSX, SQLite, or ZIP)")

    def clean_source_file(self):
        source = self.cleaned_data["source_file"]
        suffix = source.name.lower().rsplit(".", 1)[-1] if "." in source.name else ""
        if suffix not in {"csv", "xlsx", "zip", "db", "sqlite", "sqlite3"}:
            raise ValidationError("Supported imports are CSV, XLSX, SQLite, or ZIP archives containing one supported employee dataset.")
        if source.size > 20 * 1024 * 1024:
            raise ValidationError("Import file must be 20 MB or smaller.")
        return source
