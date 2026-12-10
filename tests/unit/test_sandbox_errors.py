"""Unit tests for psycopg error translation in the Postgres sandbox (plan decision D)."""

import psycopg

from pg_optima.infra.postgres.sandbox import translate_psycopg_error
from pg_optima.infra.protocols import (
    FailureCode,
    SandboxError,
    SandboxRuntimeError,
    SandboxSchemaMismatchError,
    SandboxTimeoutError,
)

_DSN_LIKE = "postgresql://sandbox_ro:password@127.0.0.1:5432/sandbox_db"


def test_query_canceled_maps_to_timeout() -> None:
    error = psycopg.errors.QueryCanceled("canceling statement due to statement timeout")

    translated = translate_psycopg_error(error)

    assert isinstance(translated, SandboxTimeoutError)
    assert translated.failure_code == FailureCode.TIMEOUT


def test_lock_not_available_maps_to_timeout() -> None:
    error = psycopg.errors.LockNotAvailable("lock timeout")

    translated = translate_psycopg_error(error)

    assert isinstance(translated, SandboxTimeoutError)


def test_datatype_mismatch_maps_to_schema_mismatch() -> None:
    error = psycopg.errors.DatatypeMismatch("column ... cannot be matched")

    translated = translate_psycopg_error(error)

    assert isinstance(translated, SandboxSchemaMismatchError)
    assert translated.failure_code == FailureCode.SCHEMA_MISMATCH


def test_syntax_error_maps_to_runtime_error() -> None:
    error = psycopg.errors.SyntaxError("syntax error")

    translated = translate_psycopg_error(error)

    assert isinstance(translated, SandboxRuntimeError)


def test_undefined_column_maps_to_runtime_error() -> None:
    error = psycopg.errors.UndefinedColumn("column does not exist")

    translated = translate_psycopg_error(error)

    assert isinstance(translated, SandboxRuntimeError)


def test_generic_psycopg_error_maps_to_runtime_error() -> None:
    error = psycopg.errors.OperationalError("boom")

    translated = translate_psycopg_error(error)

    assert isinstance(translated, SandboxRuntimeError)


def test_translated_message_is_sanitized() -> None:
    error = psycopg.errors.QueryCanceled(f"connection failed: {_DSN_LIKE}")

    message = str(translate_psycopg_error(error))

    assert "QueryCanceled" in message
    assert "postgresql://" not in message
    assert "password" not in message


def test_translation_returns_exception_not_raises() -> None:
    error = psycopg.errors.OperationalError("boom")

    translated = translate_psycopg_error(error)

    assert isinstance(translated, SandboxError)
