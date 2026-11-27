from django.contrib import admin

from .models import ActivityLog


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    """Logs are evidence: view-only, with no add, edit or delete from the admin."""

    list_display = ['created_at', 'user', 'action', 'target_type', 'target_repr', 'ip_address']
    list_filter = ['action', 'target_type', 'created_at']
    search_fields = ['target_repr', 'details', 'ip_address', 'user__username']
    date_hierarchy = 'created_at'
    readonly_fields = [
        'id', 'user', 'action', 'target_type', 'target_repr',
        'details', 'ip_address', 'created_at',
    ]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
