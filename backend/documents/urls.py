from django.urls import path
from . import views
from . import control_views

app_name = 'documents'

urlpatterns = [
    path('masterlist/', control_views.Masterlist.as_view(), name='masterlist'),
    path('requests/', control_views.RequestList.as_view(), name='request_list'),
    path('requests/new/', control_views.RequestCreate.as_view(), name='request_create'),
    path('requests/<int:pk>/', control_views.RequestDetail.as_view(), name='request_detail'),
    path('requests/<int:pk>/transition/', control_views.RequestTransition.as_view(), name='request_transition'),
    path('<int:pk>/versions/', control_views.VersionList.as_view(), name='versions'),
    path('<int:pk>/versions/new/', control_views.VersionCreate.as_view(), name='version_create'),
    path('versions/<int:pk>/decision/', control_views.VersionDecision.as_view(), name='version_decision'),
    path('', views.DocumentListView.as_view(), name='document_list'),
    path('create/', views.DocumentCreateView.as_view(), name='document_create'),
    path('<int:pk>/approve/', views.DocumentApproveView.as_view(), name='document_approve'),
    path('deleted/', views.DeletedDocumentListView.as_view(), name='document_deleted_list'),
    path('<int:pk>/', views.DocumentDetailView.as_view(), name='document_detail'),
    path('<int:pk>/edit/', views.DocumentUpdateView.as_view(), name='document_edit'),
    path('<int:pk>/delete/', views.DocumentDeleteView.as_view(), name='document_delete'),
    path('<int:pk>/restore/', views.DocumentRestoreView.as_view(), name='document_restore'),
    path('<int:pk>/status/', views.DocumentWorkflowView.as_view(), name='document_status'),
    path('<int:pk>/assign/', views.DocumentAssignmentView.as_view(), name='document_assign'),
    path('<int:pk>/attachments/upload/', views.DocumentAttachmentUploadView.as_view(), name='document_attachment_upload'),
    path('attachments/<int:pk>/preview/', views.DocumentAttachmentPreviewView.as_view(), name='document_attachment_preview'),
    path('attachments/<int:pk>/content/', views.DocumentAttachmentContentView.as_view(), name='document_attachment_content'),
    path('attachments/<int:pk>/download/', views.DocumentAttachmentDownloadView.as_view(), name='document_attachment_download'),
]
