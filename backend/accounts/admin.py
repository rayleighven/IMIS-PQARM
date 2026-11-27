from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Admin configuration for custom User model."""
    list_display = ['username', 'email', 'first_name', 'last_name', 'role', 'is_active', 'privacy_accepted_at']
    list_filter = ['role', 'is_active', 'is_staff', 'is_superuser']
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Office Role & Privacy', {'fields': ('role', 'privacy_accepted_at')}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Office Role & Privacy', {'fields': ('role', 'privacy_accepted_at')}),
    )
