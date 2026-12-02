from django.urls import path
from . import views

app_name = 'officeprofile'
urlpatterns = [
    path('pqarm', views.public_profile, name='public'),
    path('pqarm/scan', views.scanner, name='scanner'),
    path('pqarm/assets/<str:kind>/<int:pk>/<str:token>/', views.public_asset, name='public_asset'),
    path('work/office-profile/', views.manage, name='manage'),
    path('work/office-profile/information/', views.information, name='information'),
    path('work/office-profile/personnel/add/', views.personnel_edit, name='personnel_create'),
    path('work/office-profile/personnel/<int:pk>/edit/', views.personnel_edit, name='personnel_edit'),
    path('work/office-profile/personnel/<int:pk>/archive/', views.personnel_archive, name='personnel_archive'),
    path('work/office-profile/personnel/<int:pk>/restore/', views.personnel_archive, {'restore': True}, name='personnel_restore'),
    path('work/office-profile/publish/', views.publish_profile, name='publish'),
    path('work/office-profile/preview/', views.preview, name='preview'),
    path('work/office-profile/images/<str:kind>/<int:pk>/<str:token>/', views.draft_asset, name='draft_asset'),
]
