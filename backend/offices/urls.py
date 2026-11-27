from django.urls import path
from . import views

app_name = 'offices'
urlpatterns = [path('', views.OfficeList.as_view(), name='list'),
               path('new/', views.OfficeCreate.as_view(), name='create'),
               path('<int:pk>/edit/', views.OfficeUpdate.as_view(), name='edit')]
