from django.urls import path
from . import views

app_name = 'activities'
urlpatterns = [path('', views.ActivityList.as_view(), name='list'),
               path('new/', views.ActivityCreate.as_view(), name='create'),
               path('<int:pk>/', views.ActivityDetail.as_view(), name='detail'),
               path('<int:pk>/edit/', views.ActivityEdit.as_view(), name='edit'),
               path('<int:pk>/transition/', views.ActivityTransition.as_view(), name='transition')]
