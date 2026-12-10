from django.urls import path

from pg_optima.config.api import api

urlpatterns = [path("api/v1/", api.urls)]
