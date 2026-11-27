"""Admin registration for compliance models.

Compliance records are evidence: they are viewable in the admin but cannot be
added, changed, or deleted from there, so every mutation funnels through the
logged UI views and the activity trail stays complete.
"""

from django.contrib import admin

from .models import BreachIncident, DataSubjectRequest, RetentionPolicy


class ComplianceModelAdmin(admin.ModelAdmin):
    """Read-only admin for compliance evidence."""

    list_filter = ['status', 'created_at']
    search_fields = []
    readonly_fields = [f.name for f in []]
    date_hierarchy = 'created_at'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DataSubjectRequest)
class DataSubjectRequestAdmin(ComplianceModelAdmin):
    list_display = [
        'requester_name', 'request_type', 'status', 'date_received',
        'handled_by', 'is_overdue',
    ]
    readonly_fields = [
        'requester_name', 'contact', 'request_type', 'details', 'date_received',
        'status', 'handled_by', 'outcome_notes', 'closed_at',
        'created_at', 'updated_at',
    ]
    search_fields = ['requester_name', 'contact', 'details']


@admin.register(RetentionPolicy)
class RetentionPolicyAdmin(ComplianceModelAdmin):
    list_display = ['doc_type', 'retention_years']
    readonly_fields = ['doc_type', 'retention_years', 'created_at', 'updated_at']
    search_fields = ['doc_type']
    list_filter = ['created_at']


@admin.register(BreachIncident)
class BreachIncidentAdmin(ComplianceModelAdmin):
    list_display = [
        'date_discovered', 'persons_affected_count', 'npc_notified',
        'persons_notified', 'status', 'reported_by',
    ]
    readonly_fields = [
        'date_discovered', 'description', 'data_affected', 'persons_affected_count',
        'cause', 'actions_taken', 'npc_notified', 'npc_notified_date',
        'persons_notified', 'persons_notified_date', 'status', 'reported_by',
        'created_at', 'updated_at',
    ]
    search_fields = ['description', 'data_affected', 'cause']
