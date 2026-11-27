from django.urls import path

from . import views

app_name = 'reminders'

urlpatterns = [
    path('', views.ReminderListView.as_view(), name='reminder_list'),
    path('create/', views.ReminderCreateView.as_view(), name='reminder_create'),
    path('feed/', views.ReminderFeedView.as_view(), name='reminder_feed'),
    path('<int:pk>/edit/', views.ReminderUpdateView.as_view(), name='reminder_edit'),
    path('<int:pk>/done/', views.ReminderDoneView.as_view(), name='reminder_done'),
    path('<int:pk>/delete/', views.ReminderDeleteView.as_view(), name='reminder_delete'),
]
