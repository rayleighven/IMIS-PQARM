"""URLs for regression tests of the retained document-dashboard builder.

The production overview is covered independently by workspace.tests.
"""
from django.urls import path
from .urls import urlpatterns as production_patterns
from .views import HomeView

urlpatterns = [path('', HomeView.as_view(), name='legacy_overview'), *production_patterns]
