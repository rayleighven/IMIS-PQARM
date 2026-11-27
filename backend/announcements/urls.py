from django.urls import path

from . import views

app_name = 'announcements'

urlpatterns = [
    path('', views.AnnouncementListView.as_view(), name='announcement_list'),
    path('archived/', views.AnnouncementArchivedListView.as_view(), name='announcement_archived_list'),
    path('create/', views.AnnouncementCreateView.as_view(), name='announcement_create'),
    path('<int:pk>/approve/', views.AnnouncementApproveView.as_view(), name='announcement_approve'),
    path('<int:pk>/', views.AnnouncementDetailView.as_view(), name='announcement_detail'),
    path('<int:pk>/edit/', views.AnnouncementUpdateView.as_view(), name='announcement_edit'),
    path('<int:pk>/archive/', views.AnnouncementArchiveView.as_view(), name='announcement_archive'),
    path('<int:pk>/unarchive/', views.AnnouncementUnarchiveView.as_view(), name='announcement_unarchive'),
    path('<int:pk>/readers/', views.AnnouncementReadersView.as_view(), name='announcement_readers'),
]
