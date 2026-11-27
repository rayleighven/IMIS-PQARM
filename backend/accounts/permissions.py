"""
Role-based access permissions for Office Document Records Management System.
Enforces discrete access permissions across roles: head, secretary, staff.
"""

from functools import wraps
from django.contrib.auth.mixins import AccessMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


class RoleRequiredMixin(AccessMixin):
    """
    CBV mixin that verifies the requesting user is authenticated and possesses
    one of the allowed roles.

    Attributes:
        allowed_roles: A string or an iterable of strings representing permitted roles.
    """
    allowed_roles = []

    def get_allowed_roles(self):
        if isinstance(self.allowed_roles, str):
            return [self.allowed_roles]
        return list(self.allowed_roles)

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()

        allowed = self.get_allowed_roles()
        user_role = getattr(request.user, 'role', None)

        if allowed and user_role not in allowed:
            raise PermissionDenied("You do not have permission to access this resource.")

        return super().dispatch(request, *args, **kwargs)


def role_required(allowed_roles):
    """
    Decorator for views that checks whether a user has a specific role.
    """
    if isinstance(allowed_roles, str):
        allowed_roles = [allowed_roles]

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('accounts:login')
            if getattr(request.user, 'role', None) not in allowed_roles:
                raise PermissionDenied("You do not have permission to access this resource.")
            return view_func(request, *args, **kwargs)
        return _wrapped_view
    return decorator
