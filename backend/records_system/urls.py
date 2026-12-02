"""
URL configuration for records_system project.
"""

from django.contrib import admin
from django.urls import path, include
from .views import HomeView
from workspace.views import Dashboard
from accounts import views as account_views

urlpatterns = [
    path('', include('officeprofile.urls', namespace='officeprofile')),
    path('admin/', admin.site.urls),
    path('', Dashboard.as_view(), name='home'),
    path('work/', include('workspace.urls', namespace='workspace')),
    path('offices/', include('offices.urls', namespace='offices')),
    path('activities/', include('activities.urls', namespace='activities')),
    path('internal-audit/', include('internalaudit.urls', namespace='internalaudit')),
    path('accounts/', include('accounts.urls', namespace='accounts')),
    path('documents/', include('documents.urls', namespace='documents')),
    path('announcements/', include('announcements.urls', namespace='announcements')),
    path('reminders/', include('reminders.urls', namespace='reminders')),
    path('auditlog/', include('auditlog.urls', namespace='auditlog')),
    path('reports/', include('reports.urls', namespace='reports')),
    path('compliance/', include('compliance.urls', namespace='compliance')),
    path('backups/', include('backups.urls', namespace='backups')),

    # Root-level auth shortcuts
    path('login/', account_views.AccountLoginView.as_view(), name='login'),
    path('logout/', account_views.AccountLogoutView.as_view(), name='logout'),
]

