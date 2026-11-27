from django.urls import path
from . import views

app_name = 'internalaudit'
urlpatterns = [path('', views.AuditList.as_view(), name='audits'),
               path('new/', views.AuditCreate.as_view(), name='audit_create'),
               path('findings/', views.FindingList.as_view(), name='findings'),
               path('findings/new/', views.FindingCreate.as_view(), name='finding_create'),
               path('findings/<int:pk>/', views.FindingDetail.as_view(), name='finding_detail'),
               path('findings/<int:pk>/edit/', views.FindingEdit.as_view(), name='finding_edit'),
               path('findings/<int:pk>/decision/', views.FindingDecision.as_view(), name='finding_decision'),
               path('actions/', views.ActionList.as_view(), name='actions'),
               path('actions/new/', views.ActionCreate.as_view(), name='action_create'),
               path('actions/<int:pk>/', views.ActionDetail.as_view(), name='action_detail'),
               path('actions/<int:pk>/transition/', views.ActionTransition.as_view(), name='action_transition')]
