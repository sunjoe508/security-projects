from django.contrib import admin
from .models import IdentityRecord, IdentityAttribute, DuplicateCandidate, VerificationSession, InvestigationCase, AuditEvent

@admin.register(IdentityRecord)
class IdentityRecordAdmin(admin.ModelAdmin):
    list_display = ("reference_code", "given_name", "family_name", "registration_status", "source_code")
    search_fields = ("reference_code", "given_name", "family_name")
    list_filter = ("registration_status", "source_code")

admin.site.register(IdentityAttribute)
admin.site.register(DuplicateCandidate)
admin.site.register(VerificationSession)
admin.site.register(InvestigationCase)

@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "actor", "action", "resource_type", "resource_id")
    readonly_fields = ("id", "actor", "action", "resource_type", "resource_id", "purpose_code", "correlation_id", "details", "timestamp")
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
