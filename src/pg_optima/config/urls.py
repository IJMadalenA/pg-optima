from django.contrib.staticfiles.views import serve
from django.urls import path, re_path

from pg_optima.config.api import api

urlpatterns = [path("api/v1/", api.urls)]
urlpatterns += [re_path(r"^static/(?P<path>.*)$", serve)]
