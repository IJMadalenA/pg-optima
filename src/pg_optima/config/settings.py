from django.templatetags.static import static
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
    # The light sidebar is painted grey #585858, so both modes use the light lockup.
    "SITE_LOGO": {
        "light": lambda request: static("brand/logo-dark.svg"),
        "dark": lambda request: static("brand/logo-dark.svg"),
    },
    "SITE_ICON": {
        "light": lambda request: static("brand/icon-light.svg"),
        "dark": lambda request: static("brand/icon-dark.svg"),
    },
    "SITE_FAVICONS": [
        {
            "rel": "icon",
            "sizes": "32x32",
            "type": "image/svg+xml",
            "href": lambda request: static("brand/favicon.svg"),
        }
    ],
    "STYLES": [lambda request: static("brand/admin.css")],
    "COLORS": {
        "primary": {
            "50": "oklch(97.5% 0.0293 245.2)",
            "100": "oklch(95.0% 0.0324 245.2)",
            "200": "oklch(89.9% 0.0385 245.2)",
            "300": "oklch(82.4% 0.0477 245.2)",
            "400": "oklch(72.4% 0.0599 245.2)",
            "500": "oklch(60.8% 0.0740 245.2)",
            "600": "oklch(49.7% 0.0875 245.2)",
            "700": "oklch(42.8% 0.0838 245.2)",
            "800": "oklch(35.8% 0.0802 245.2)",
            "900": "oklch(28.8% 0.0765 245.2)",
            "950": "oklch(21.9% 0.0728 245.2)",
        },
        "base": {
            "50": "oklch(97.6% 0.0000 89.9)",
            "100": "oklch(95.1% 0.0000 89.9)",
            "200": "oklch(90.2% 0.0000 89.9)",
            "300": "oklch(82.9% 0.0000 89.9)",
            "400": "oklch(73.1% 0.0000 89.9)",
            "500": "oklch(61.8% 0.0000 89.9)",
            "600": "oklch(51.0% 0.0000 89.9)",
            "700": "oklch(43.9% 0.0000 89.9)",
            "800": "oklch(36.7% 0.0000 89.9)",
            "900": "oklch(29.6% 0.0000 89.9)",
            "950": "oklch(22.5% 0.0000 89.9)",
        },
    },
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
