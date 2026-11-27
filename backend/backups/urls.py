from django.urls import path

from . import views

app_name = 'backups'

urlpatterns = [
    path('backup-now/', views.BackupNowView.as_view(), name='backup_now'),
    path('list/', views.BackupListView.as_view(), name='backup_list'),
    path('delete/<str:backup_filename>/', views.DeleteBackupView.as_view(), name='delete_backup'),
]