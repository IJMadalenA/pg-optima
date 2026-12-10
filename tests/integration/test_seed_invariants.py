"""Seed and privilege invariants of the docker compose sandbox database."""

import psycopg
import pytest
from psycopg import sql

from pg_optima.config.env import Settings

pytestmark = pytest.mark.integration

EXPECTED_ROW_COUNTS = {
    "customers": 50_000,
    "products": 5_000,
    "orders": 200_000,
    "order_items": 600_000,
    "audit_events": 300_000,
}


@pytest.fixture
def conn():
    try:
        connection = psycopg.connect(Settings(_env_file=None).sandbox_ro_dsn, connect_timeout=2)
    except psycopg.Error as exc:
        pytest.skip(f"sandbox_db no disponible: {exc}")
    try:
        yield connection
    finally:
        connection.close()


@pytest.mark.parametrize(("table", "expected"), EXPECTED_ROW_COUNTS.items())
def test_seed_row_count(conn, table: str, expected: int) -> None:
    row = conn.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))).fetchone()
    assert row is not None
    assert row[0] == expected, f"{table}: seeded {row[0]} rows, expected {expected}"


def test_sandbox_roles_have_no_admin_attributes(conn) -> None:
    rows = conn.execute(
        "SELECT rolname, rolsuper, rolcreatedb, rolcreaterole"
        " FROM pg_roles WHERE rolname IN ('sandbox_ro', 'sandbox_ddl')"
    ).fetchall()
    assert {row[0] for row in rows} == {"sandbox_ro", "sandbox_ddl"}
    for rolname, rolsuper, rolcreatedb, rolcreaterole in rows:
        assert (rolsuper, rolcreatedb, rolcreaterole) == (False, False, False), (
            f"{rolname} must not be superuser, createdb or createrole"
        )


def test_sandbox_ro_cannot_create_temp_objects(conn) -> None:
    row = conn.execute(
        "SELECT has_database_privilege(current_user, current_database(), 'TEMP')"
    ).fetchone()
    assert row is not None
    assert row[0] is False, "sandbox_ro must not have TEMP on the sandbox database"


def test_public_schema_has_expected_index_count(conn) -> None:
    row = conn.execute("SELECT count(*) FROM pg_indexes WHERE schemaname = 'public'").fetchone()
    assert row is not None
    assert row[0] == 7, f"public schema has {row[0]} indexes, expected 7"


def test_sandbox_ro_cannot_insert_audit_events(conn) -> None:
    with pytest.raises(psycopg.Error):
        conn.execute(
            "INSERT INTO audit_events"
            " (entity_type, entity_id, event_type, payload, created_at)"
            " VALUES ('order', 1, 'created', '{}'::jsonb, now())"
        )
    conn.rollback()
