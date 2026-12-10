"""Unit tests for the single-statement guard used by the Postgres sandbox executor."""

import pytest
from sqlglot import exp

from pg_optima.infra.postgres.sandbox import parse_single_statement
from pg_optima.infra.protocols import SandboxRuntimeError


def test_single_select_parses() -> None:
    statement = parse_single_statement("SELECT 1", context="measure")

    assert isinstance(statement, exp.Select)


def test_trailing_semicolon_allowed() -> None:
    statement = parse_single_statement("SELECT 1;", context="measure")

    assert isinstance(statement, exp.Select)


def test_multi_statement_rejected() -> None:
    with pytest.raises(SandboxRuntimeError, match="measure"):
        parse_single_statement("SELECT 1; COMMIT", context="measure")


@pytest.mark.parametrize(
    "statement",
    ["COMMIT", "ROLLBACK", "BEGIN", "SET TRANSACTION READ ONLY"],
)
def test_transaction_control_rejected(statement: str) -> None:
    with pytest.raises(SandboxRuntimeError):
        parse_single_statement(statement, context="measure")


def test_create_index_single_statement_allowed() -> None:
    statement = parse_single_statement("CREATE INDEX idx_x ON orders (status)", context="index")

    assert isinstance(statement, exp.Create)


def test_multi_statement_index_rejected() -> None:
    with pytest.raises(SandboxRuntimeError):
        parse_single_statement("CREATE INDEX idx_x ON orders (status); COMMIT", context="index")


def test_invalid_sql_rejected() -> None:
    with pytest.raises(SandboxRuntimeError):
        parse_single_statement("SELECT FROM WHERE", context="measure")


def test_message_has_no_dsn() -> None:
    dsn = "postgresql://sandbox_ro:password@127.0.0.1:5432/sandbox_db"

    with pytest.raises(SandboxRuntimeError) as excinfo:
        parse_single_statement(dsn, context="measure")

    message = str(excinfo.value)
    assert "postgresql://" not in message
    assert "password" not in message


@pytest.mark.parametrize("sql_text", ["SELECT 'unclosed", "SELECT 1 /* unclosed"])
def test_tokenizer_errors_are_translated(sql_text: str) -> None:
    with pytest.raises(SandboxRuntimeError) as excinfo:
        parse_single_statement(sql_text, context="measure")

    message = str(excinfo.value)
    assert "postgresql://" not in message
    assert "password" not in message
