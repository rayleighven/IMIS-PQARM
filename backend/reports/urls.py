from django.urls import path

from . import views

app_name = 'reports'

urlpatterns = [
    path('', views.ReportView.as_view(), name='report_list'),
    path('export/<str:report_type>/<str:format>/', views.ReportExportView.as_view(), name='report_export'),
]
