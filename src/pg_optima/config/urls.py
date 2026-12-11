from django.contrib import admin
from django.contrib.staticfiles.views import serve
from django.urls import include, path, re_path
from django.views.generic import RedirectView

from pg_optima.config.api import api

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", api.urls),
    path("dashboard/", include("pg_optima.features.dashboard.urls")),
    path("", RedirectView.as_view(url="/dashboard/", permanent=False)),
]
urlpatterns += [re_path(r"^static/(?P<path>.*)$", serve)]
