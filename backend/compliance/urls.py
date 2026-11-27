from django.urls import path

from . import views

app_name = 'compliance'

urlpatterns = [
    # Data subject requests (Head & Secretary)
    path('requests/', views.DataSubjectRequestListView.as_view(), name='request_list'),
    path('requests/create/', views.DataSubjectRequestCreateView.as_view(), name='request_create'),
    path('requests/<int:pk>/edit/', views.DataSubjectRequestUpdateView.as_view(), name='request_edit'),
    path('requests/<int:pk>/close/', views.DataSubjectRequestCloseView.as_view(), name='request_close'),

    # Retention policies (Head only)
    path('retention/', views.RetentionPolicyListView.as_view(), name='retention_list'),
    path('retention/create/', views.RetentionPolicyCreateView.as_view(), name='retention_create'),
    path('retention/<int:pk>/edit/', views.RetentionPolicyUpdateView.as_view(), name='retention_edit'),
    path('retention/<int:pk>/delete/', views.RetentionPolicyDeleteView.as_view(), name='retention_delete'),

    # Retention disposal (Head only)
    path('retention/disposal/', views.RetentionDisposalListView.as_view(), name='retention_disposal'),
    path('retention/disposal/<int:pk>/dispose/', views.RetentionDisposeView.as_view(), name='retention_dispose'),

    # Breach incidents (Head only)
    path('breaches/', views.BreachIncidentListView.as_view(), name='breach_list'),
    path('breaches/create/', views.BreachIncidentCreateView.as_view(), name='breach_create'),
    path('breaches/<int:pk>/edit/', views.BreachIncidentUpdateView.as_view(), name='breach_edit'),
]
