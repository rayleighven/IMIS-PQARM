from django.contrib import admin
from .models import Document


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = [
        'reference_number',
        'title',
        'doc_type',
        'direction',
        'party',
        'date_received_sent',
        'due_date',
        'status',
        'assigned_to',
        'is_deleted',
        'is_approved',
    ]
    list_filter = ['status', 'direction', 'doc_type', 'is_deleted', 'date_received_sent']
    search_fields = ['reference_number', 'title', 'party']
    readonly_fields = [
        'reference_number', 'created_by', 'created_at', 'updated_at',
        'deleted_by', 'deleted_at', 'is_deleted', 'is_approved', 'approved_by', 'approved_at',
    ]

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if getattr(request.user, 'is_head', False):
            return queryset
        return queryset.visible_for_user(request.user).active()

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
            obj.reference_number = Document.generate_reference_number(obj.date_received_sent.year)
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return bool(request.user.is_authenticated and getattr(request.user, 'is_head', False))
