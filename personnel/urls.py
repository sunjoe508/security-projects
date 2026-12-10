from django.urls import path

from . import views, import_views

urlpatterns = [
    path("", views.dashboard, name="personnel_dashboard"),
    path("employees/", views.employee_list, name="personnel_employee_list"),
    path("employees/new/", views.employee_create, name="personnel_employee_create"),
    path("employees/passwords/", views.employee_passwords, name="personnel_employee_passwords"),
    path("employees/<int:employee_id>/", views.employee_detail, name="personnel_employee_detail"),
    path("employees/<int:employee_id>/edit/", views.employee_edit, name="personnel_employee_edit"),
    path("employees/<int:employee_id>/photo/", views.employee_photo, name="personnel_employee_photo"),
    path("my-attendance/", views.my_attendance, name="personnel_my_attendance"),
    path("clock/<str:action>/", views.attendance_clock, name="personnel_attendance_clock"),
    path("attendance/", views.attendance_list, name="personnel_attendance_list"),
    path("attendance/new/", views.attendance_edit, name="personnel_attendance_create"),
    path("attendance/<int:record_id>/edit/", views.attendance_edit, name="personnel_attendance_edit"),
    path("reports/attendance/", views.attendance_report, name="personnel_attendance_report"),
    path("database-import/", import_views.import_list, name="personnel_import_list"),
    path("database-import/backup/", import_views.database_backup, name="personnel_database_backup"),
    path("database-import/<int:batch_id>/preview/", import_views.import_preview, name="personnel_import_preview"),
    path("database-import/<int:batch_id>/commit/", import_views.import_commit, name="personnel_import_commit"),
    path("database-import/<int:batch_id>/cancel/", import_views.import_cancel, name="personnel_import_cancel"),
]
