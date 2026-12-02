from django.contrib import messages
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import (
    INTERNAL_RESET_SESSION_TOKEN, LoginView, LogoutView, PasswordChangeView, PasswordResetConfirmView,
)
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables
from django.views import View
from django.views.generic import CreateView, FormView, ListView, TemplateView, UpdateView

from auditlog.models import ActivityLog
from auditlog.services import log_action

from .credentials import (
    CredentialDeliveryError, account_setup_token, credential_email_issue,
    issue_account_credentials, issue_account_setup,
)
from .forms import (
    AccountAuthenticationForm, AccountPasswordChangeForm,
    UserCreateForm, UserPasswordResetForm, UserRoleEditForm,
)
from .permissions import RoleRequiredMixin

User = get_user_model()


class AccountLoginView(LoginView):
    """Sign-in view with brute-force protection handled by django-axes."""
    template_name = 'workspace/login.html'
    redirect_authenticated_user = True
    authentication_form = AccountAuthenticationForm

    def get_success_url(self):
        if self.request.user.must_change_password:
            return reverse('accounts:password_change')
        return super().get_success_url()

    def form_valid(self, form):
        response = super().form_valid(form)
        log_action(
            self.request, ActivityLog.ACTION_LOGIN, form.get_user(),
            'User signed in successfully.',
        )
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['title'] = 'Sign In · PQARM IMIS'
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


class AccountPasswordHelpView(TemplateView):
    """Explain the existing Director-assisted emailed reset process."""
    template_name = 'workspace/password_help.html'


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
    form_class = AccountPasswordChangeForm
    success_url = reverse_lazy('home')

    def form_valid(self, form):
        with transaction.atomic():
            current_user = User.objects.select_for_update().get(pk=form.user.pk)
            if current_user.password != form.user.password:
                form.add_error(None, 'Your credentials changed during this request. Sign in again before changing your password.')
                return self.form_invalid(form)
            if current_user.temporary_password_is_expired:
                form.add_error(None, 'Your temporary password has expired. Ask the PQARM Director to email a new one.')
                return self.form_invalid(form)
            form.user = current_user
            form.user.must_change_password = False
            form.user.temporary_password_expires_at = None
            response = super().form_valid(form)
            log_action(
                self.request, ActivityLog.ACTION_PASSWORD_CHANGE, form.user,
                'User changed their own password.',
            )
        messages.success(self.request, "Your password has been changed successfully.")
        return response


class UserPasswordSetupView(PasswordResetConfirmView):
    """Allow the recipient of a setup link to set their first password."""
    template_name = 'accounts/password_setup.html'
    token_generator = account_setup_token
    success_url = reverse_lazy('accounts:login')

    @transaction.atomic
    @sensitive_variables('session_token')
    def form_valid(self, form):
        current_user = User.objects.select_for_update().filter(pk=self.user.pk).first()
        session_token = self.request.session.get(INTERNAL_RESET_SESSION_TOKEN)
        if not self.token_generator.check_token(current_user, session_token):
            self.validlink = False
            return self.render_to_response(self.get_context_data())

        form.user = current_user
        current_user.must_change_password = False
        current_user.temporary_password_expires_at = None
        response = super().form_valid(form)
        log_action(self.request, ActivityLog.ACTION_PASSWORD_CHANGE, current_user,
                   'Personal password set using a one-time setup link.')
        messages.success(self.request, f"Password saved. Sign in as '{current_user.username}'.")
        return response


@never_cache
@sensitive_variables()
def render_account_setup(request, user):
    user, setup_url = issue_account_setup(user, request)
    response = render(request, 'accounts/user_setup_link.html', {
        'target_user': user,
        'setup_url': setup_url,
        'setup_hours': settings.IMIS_TEMPORARY_PASSWORD_HOURS,
    })
    response['Referrer-Policy'] = 'no-referrer'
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
    """Register a user with an emailed temporary password or a setup link."""
    model = User
    form_class = UserCreateForm
    template_name = 'accounts/user_create.html'
    success_url = reverse_lazy('accounts:user_list')
    allowed_roles = [User.ROLE_HEAD]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['email_setup_issue'] = credential_email_issue()
        context['setup_hours'] = settings.IMIS_TEMPORARY_PASSWORD_HOURS
        return context

    def form_valid(self, form):
        user = form.save(commit=False)
        if self.request.POST.get('delivery') == 'setup_link':
            return render_account_setup(self.request, user)
        try:
            self.object = issue_account_credentials(user, self.request)
        except CredentialDeliveryError as exc:
            form.add_error(None, f'{exc} The account was not created.')
            return self.form_invalid(form)
        messages.success(
            self.request,
            f"Account '{self.object.username}' created. IMIS emailed sign-in details directly to the user."
        )
        return redirect(self.success_url)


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
    """Email a fresh password or replace the link for an account awaiting setup."""
    form_class = UserPasswordResetForm
    template_name = 'accounts/user_reset_password.html'
    success_url = reverse_lazy('accounts:user_list')
    allowed_roles = [User.ROLE_HEAD]

    def get_target_user(self):
        if not hasattr(self, 'target_user'):
            self.target_user = get_object_or_404(User, pk=self.kwargs['pk'])
        return self.target_user

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        target = self.get_target_user()
        context['target_user'] = target
        context['title'] = f"Reset Password: {target.username}"
        context['email_setup_issue'] = credential_email_issue()
        return context

    def form_valid(self, form):
        target = self.get_target_user()
        use_setup_link = self.request.POST.get('delivery') == 'setup_link'
        try:
            if use_setup_link:
                return render_account_setup(self.request, target)
            self.target_user = issue_account_credentials(target, self.request)
        except CredentialDeliveryError as exc:
            form.add_error(None, str(exc) if use_setup_link else f'{exc} The existing password was not changed.')
            return self.form_invalid(form)
        messages.success(self.request, f"IMIS emailed a new temporary password directly to '{self.target_user.username}'.")
        return super().form_valid(form)
