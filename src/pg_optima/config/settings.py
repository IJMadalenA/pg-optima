from pg_optima.config.env import get_settings

config = get_settings()

SECRET_KEY = config.django_secret_key.get_secret_value()
DEBUG = config.debug
ALLOWED_HOSTS = config.allowed_hosts

INSTALLED_APPS: list[str] = [
    "django.contrib.staticfiles",
    "ninja",
    "pg_optima.features.audit_sql",
]
MIDDLEWARE: list[str] = []
ROOT_URLCONF = "pg_optima.config.urls"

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
        "OPTIONS": {"context_processors": []},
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
