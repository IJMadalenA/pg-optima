from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("runs/", views.run_list, name="runs"),
    path("runs/<uuid:run_id>/", views.run_detail, name="run_detail"),
    path("errors/", views.error_list, name="errors"),
    path("schema/", views.schema_view, name="schema"),
    path("settings/", views.settings_view, name="settings"),
]
