from django.urls import path
from . import views

app_name = 'workspace'
urlpatterns = [path('my-work/', views.MyWork.as_view(), name='my_work'),
               path('notifications/', views.Notifications.as_view(), name='notifications'),
               path('search/', views.Search.as_view(), name='search'),
               path('reports/', views.Reports.as_view(), name='reports')]
