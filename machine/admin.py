from django.contrib import admin

from .models import AuditEvent

@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "actor", "action", "resource_type", "resource_id")
    readonly_fields = ("id", "actor", "action", "resource_type", "resource_id", "purpose_code", "correlation_id", "details", "timestamp")

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
