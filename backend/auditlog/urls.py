from django.urls import path

from . import views

app_name = 'auditlog'

urlpatterns = [
    path('', views.ActivityLogListView.as_view(), name='activity_log_list'),
]
