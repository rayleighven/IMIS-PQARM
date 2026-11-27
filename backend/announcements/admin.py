from django.contrib import admin
from django.db.models import Q
from django.utils import timezone

from .models import Announcement, AnnouncementRead


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ['title', 'pinned', 'expires_at', 'is_approved', 'is_archived', 'created_by', 'created_at']
    list_filter = ['pinned', 'is_archived', 'created_at']
    search_fields = ['title', 'body']
    readonly_fields = ['created_by', 'created_at', 'updated_at', 'is_approved', 'is_archived', 'approved_by', 'approved_at']

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        if getattr(request.user, 'is_head', False):
            return queryset
        return queryset.filter(is_archived=False).filter(
            Q(is_approved=True) | Q(created_by=request.user),
        )

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        if getattr(request.user, 'is_head', False):
            if not change:
                obj.is_approved = True
                obj.approved_by = request.user
                obj.approved_at = timezone.now()
        else:
            obj.is_approved = False
            obj.approved_by = None
            obj.approved_at = None
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return bool(request.user.is_authenticated and getattr(request.user, 'is_head', False))


@admin.register(AnnouncementRead)
class AnnouncementReadAdmin(admin.ModelAdmin):
    list_display = ['announcement', 'user', 'read_at']
    list_filter = ['read_at']
    search_fields = ['announcement__title', 'user__username']
    readonly_fields = ['read_at']
