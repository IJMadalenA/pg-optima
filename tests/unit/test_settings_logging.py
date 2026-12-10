"""Unit tests for the Django LOGGING configuration of the pg_optima package."""

import json
import logging

from django.conf import settings as django_settings


def _logging_config() -> dict[str, object]:
    config = getattr(django_settings, "LOGGING", None)
    assert isinstance(config, dict), "settings.LOGGING must be a dict"
    return config


def test_pg_optima_logger_is_configured_at_info_with_stream_handler() -> None:
    config = _logging_config()
    loggers = config.get("loggers")
    assert isinstance(loggers, dict)
    logger_config = loggers.get("pg_optima")
    assert isinstance(logger_config, dict)
    assert logger_config.get("level") in ("INFO", logging.INFO)

    handler_names = logger_config.get("handlers") or []
    handlers = config.get("handlers")
    assert isinstance(handlers, dict)
    stream_handlers = [
        handlers[name]
        for name in handler_names
        if isinstance(handlers.get(name), dict)
        and str(handlers[name].get("class", "")).endswith("StreamHandler")
    ]
    assert stream_handlers, "the pg_optima logger must use a stream handler"


def test_pg_optima_audit_records_are_emitted_and_captured() -> None:
    logger = logging.getLogger("pg_optima")
    assert logger.getEffectiveLevel() <= logging.INFO

    records: list[logging.LogRecord] = []

    class _ListHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    handler = _ListHandler()
    logger.addHandler(handler)
    try:
        logging.getLogger("pg_optima.audit").info("audit closure probe")
    finally:
        logger.removeHandler(handler)

    assert [record.getMessage() for record in records] == ["audit closure probe"]


def test_logging_config_contains_no_secret_values() -> None:
    config = _logging_config()
    serialized = json.dumps(config, default=str, sort_keys=True)

    secret_values = [
        str(getattr(django_settings, "SECRET_KEY", "")),
        str(django_settings.DATABASES["default"].get("PASSWORD", "")),
    ]
    for secret in secret_values:
        if secret:
            assert secret not in serialized
