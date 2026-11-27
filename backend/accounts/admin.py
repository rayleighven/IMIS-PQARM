from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Use the same credential policy for Django admin and the PQARM workspace."""
    list_display = ['username', 'email', 'first_name', 'last_name', 'role', 'is_active', 'privacy_accepted_at']
    list_filter = ['role', 'is_active', 'is_staff', 'is_superuser']

    def _require_director(self, request):
        if not request.user.is_director:
            raise PermissionDenied

    def add_view(self, request, form_url='', extra_context=None):
        self._require_director(request)
        return redirect('accounts:user_create')

    def change_view(self, request, object_id, form_url='', extra_context=None):
        self._require_director(request)
        target = get_object_or_404(User, pk=object_id)
        return redirect('accounts:user_role_edit', pk=target.pk)

    def user_change_password(self, request, id, form_url=''):
        self._require_director(request)
        target = get_object_or_404(User, pk=id)
        return redirect('accounts:user_reset_password', pk=target.pk)
