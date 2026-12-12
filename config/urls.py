"""Root URL configuration."""
from django.contrib import admin
from django.urls import include, path

from planner.views import dashboard

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("planner.urls")),
    path("", dashboard, name="dashboard"),
]
