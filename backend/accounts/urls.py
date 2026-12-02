from django.urls import path
from . import views

app_name = 'accounts'

urlpatterns = [
    path('login/', views.AccountLoginView.as_view(), name='login'),
    path('logout/', views.AccountLogoutView.as_view(), name='logout'),
    path('password-help/', views.AccountPasswordHelpView.as_view(), name='password_help'),
    path('password-change/', views.UserPasswordChangeView.as_view(), name='password_change'),
    path('setup/<uidb64>/<token>/', views.UserPasswordSetupView.as_view(), name='password_setup'),
    path('privacy-notice/', views.PrivacyNoticeView.as_view(), name='privacy_notice'),
    path('privacy-accept/', views.PrivacyAcceptView.as_view(), name='privacy_accept'),
    path('users/', views.UserListView.as_view(), name='user_list'),
    path('users/create/', views.UserCreateView.as_view(), name='user_create'),
    path('users/<int:pk>/role/', views.UserRoleEditView.as_view(), name='user_role_edit'),
    path('users/<int:pk>/toggle-active/', views.UserToggleActiveView.as_view(), name='user_toggle_active'),
    path('users/<int:pk>/reset-password/', views.UserResetPasswordView.as_view(), name='user_reset_password'),
]
