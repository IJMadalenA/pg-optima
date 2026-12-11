from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from pg_optima.config.env import get_settings

config = get_settings()

SECRET_KEY = config.django_secret_key.get_secret_value()
DEBUG = config.debug
ALLOWED_HOSTS = config.allowed_hosts

INSTALLED_APPS: list[str] = [
    "unfold",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "ninja",
    "pg_optima.features.audit_sql",
    "pg_optima.features.dashboard",
]
MIDDLEWARE: list[str] = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "pg_optima.config.urls"

LOGIN_URL = "/admin/login/"
LOGIN_REDIRECT_URL = "/dashboard/"

UNFOLD = {
    "SITE_TITLE": "pg-optima",
    "SITE_HEADER": "pg-optima",
    "SITE_URL": "/",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "SIDEBAR": {
        "navigation": [
            {
                "title": _("pg-optima"),
                "separator": True,
                "items": [
                    {
                        "title": _("Dashboard"),
                        "icon": "dashboard",
                        "link": reverse_lazy("dashboard:home"),
                        "permission": lambda request: request.user.is_staff,
                    },
                    {
                        "title": _("Hallazgos"),
                        "icon": "search",
                        "link": reverse_lazy("dashboard:runs"),
                        "permission": lambda request: request.user.is_staff,
                    },
                    {
                        "title": _("Errores"),
                        "icon": "bug_report",
                        "link": reverse_lazy("dashboard:errors"),
                        "permission": lambda request: request.user.is_staff,
                    },
                    {
                        "title": _("Esquema"),
                        "icon": "schema",
                        "link": reverse_lazy("dashboard:schema"),
                        "permission": lambda request: request.user.is_staff,
                    },
                    {
                        "title": _("Configuración"),
                        "icon": "settings",
                        "link": reverse_lazy("dashboard:settings"),
                        "permission": lambda request: request.user.is_staff,
                    },
                    {
                        "title": _("Admin"),
                        "icon": "admin_panel_settings",
                        "link": reverse_lazy("admin:index"),
                        "permission": lambda request: request.user.is_staff,
                    },
                ],
            }
        ]
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {"format": "%(message)s"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "plain",
        },
    },
    "loggers": {
        "pg_optima": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": True,
        },
    },
}

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config.app_db_name,
        "USER": config.app_db_user,
        "PASSWORD": config.app_db_password.get_secret_value(),
        "HOST": config.app_db_host,
        "PORT": config.app_db_port,
    }
}

STATIC_URL = "/static/"

USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
