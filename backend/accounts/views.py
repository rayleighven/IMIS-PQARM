from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, LogoutView, PasswordChangeView
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, FormView, ListView, TemplateView, UpdateView

from auditlog.models import ActivityLog
from auditlog.services import log_action

from .forms import UserCreateForm, UserPasswordResetForm, UserRoleEditForm
from .permissions import RoleRequiredMixin

User = get_user_model()


class AccountLoginView(LoginView):
    """Sign-in view with brute-force protection handled by django-axes."""
    template_name = 'accounts/login.html'
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(
            self.request, ActivityLog.ACTION_LOGIN, form.get_user(),
            'User signed in successfully.',
        )
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Sign In - Office Records System'
        return context


class AccountLogoutView(LogoutView):
    """Sign-out view redirecting to login page with notice."""
    next_page = reverse_lazy('accounts:login')

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            messages.info(request, "You have been logged out successfully.")
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            # Log while the user is still attached to the request.
            log_action(request, ActivityLog.ACTION_LOGOUT, request.user, 'User signed out.')
        return super().post(request, *args, **kwargs)


class PrivacyNoticeView(TemplateView):
    """Displays the office data privacy policy (accessible public and authenticated)."""
    template_name = 'accounts/privacy_notice.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Privacy Compliance Notice - Office Records'
        return context


class PrivacyAcceptView(LoginRequiredMixin, View):
    """Records the timestamp of privacy compliance acceptance."""

    def post(self, request, *args, **kwargs):
        user = request.user
        user.privacy_accepted_at = timezone.now()
        user.save(update_fields=['privacy_accepted_at'])
        messages.success(request, "Privacy compliance policy accepted. Welcome to the records system.")
        return redirect('home')


class UserPasswordChangeView(LoginRequiredMixin, PasswordChangeView):
    """Allows any authenticated user to update their own password."""
    template_name = 'accounts/password_change.html'
    success_url = reverse_lazy('home')

    def form_valid(self, form):
        response = super().form_valid(form)
        update_session_auth_hash(self.request, form.user)
        log_action(
            self.request, ActivityLog.ACTION_PASSWORD_CHANGE, form.user,
            'User changed their own password.',
        )
        messages.success(self.request, "Your password has been changed successfully.")
        return response


# --- Head of Office User Management Views ---


class UserListView(LoginRequiredMixin, RoleRequiredMixin, ListView):
    """Lists all user accounts in the office (Head role only)."""
    model = User
    template_name = 'accounts/user_list.html'
    context_object_name = 'users'
    ordering = ['username']
    allowed_roles = [User.ROLE_HEAD]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'User Management - Office Records'
        return context


class UserCreateView(LoginRequiredMixin, RoleRequiredMixin, CreateView):
    """Creates a new user account with initial role and temporary password (Head role only)."""
    model = User
    form_class = UserCreateForm
    template_name = 'accounts/user_create.html'
    success_url = reverse_lazy('accounts:user_list')
    allowed_roles = [User.ROLE_HEAD]

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(
            self.request, ActivityLog.ACTION_USER_CREATE, self.object,
            f"Created account with role {self.object.get_role_display()}.",
        )
        messages.success(
            self.request,
            f"Account for '{self.object.username}' ({self.object.get_role_display()}) created successfully."
        )
        return response


class UserRoleEditView(LoginRequiredMixin, RoleRequiredMixin, UpdateView):
    """Modifies a user's role and profile details (Head role only)."""
    model = User
    form_class = UserRoleEditForm
    template_name = 'accounts/user_role_edit.html'
    success_url = reverse_lazy('accounts:user_list')
    allowed_roles = [User.ROLE_HEAD]

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['current_user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        # Form validation mutates self.object; read the previous role from the DB.
        old_role = User.objects.values_list('role', flat=True).get(pk=self.object.pk)
        old_role = User(role=old_role).get_role_display()
        response = super().form_valid(form)
        log_action(
            self.request, ActivityLog.ACTION_USER_EDIT, self.object,
            f"Role changed from {old_role} to {self.object.get_role_display()}; profile updated.",
        )
        messages.success(self.request, f"Updated role/profile for user '{self.object.username}'.")
        return response


class UserToggleActiveView(LoginRequiredMixin, RoleRequiredMixin, View):
    """Toggles account active status (activate/deactivate). Head cannot deactivate self."""
    allowed_roles = [User.ROLE_HEAD]

    def post(self, request, pk, *args, **kwargs):
        target_user = get_object_or_404(User, pk=pk)

        # Rule: A user cannot deactivate themselves
        if target_user.pk == request.user.pk:
            messages.error(request, "Action denied: You cannot deactivate your own account.")
            return redirect('accounts:user_list')

        target_user.is_active = not target_user.is_active
        target_user.save(update_fields=['is_active'])

        state = "activated" if target_user.is_active else "deactivated"
        action = (
            ActivityLog.ACTION_USER_ACTIVATE if target_user.is_active
            else ActivityLog.ACTION_USER_DEACTIVATE
        )
        log_action(request, action, target_user, f"Account '{target_user.username}' {state}.")
        messages.success(request, f"Account '{target_user.username}' has been {state}.")
        return redirect('accounts:user_list')


class UserResetPasswordView(LoginRequiredMixin, RoleRequiredMixin, FormView):
    """Allows Head to reset a user's password directly."""
    form_class = UserPasswordResetForm
    template_name = 'accounts/user_reset_password.html'
    success_url = reverse_lazy('accounts:user_list')
    allowed_roles = [User.ROLE_HEAD]

    def dispatch(self, request, *args, **kwargs):
        self.target_user = get_object_or_404(User, pk=self.kwargs['pk'])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['target_user'] = self.target_user
        context['title'] = f"Reset Password: {self.target_user.username}"
        return context

    def form_valid(self, form):
        new_password = form.cleaned_data['new_password']
        self.target_user.set_password(new_password)
        self.target_user.save()
        log_action(
            self.request, ActivityLog.ACTION_PASSWORD_RESET, self.target_user,
            'Password reset by Head of Office.',
        )
        messages.success(self.request, f"Password for user '{self.target_user.username}' was reset successfully.")
        return super().form_valid(form)
