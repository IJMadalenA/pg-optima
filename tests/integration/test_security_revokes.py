"""Destructive pg_catalog helpers must not be executable by sandbox_ro.

Every live call is gated behind a privilege assertion so a RED baseline can
never execute the backend-killing or data-leaking inner SQL.
"""

import psycopg
import pytest

from pg_optima.config.env import Settings

pytestmark = pytest.mark.integration

SECRET_EMAIL = "customer1@example.com"


@pytest.fixture
def settings() -> Settings:
    settings = Settings(_env_file=None)
    try:
        with psycopg.connect(settings.sandbox_ro_dsn, connect_timeout=2):
            pass
    except psycopg.Error as exc:
        pytest.fail(f"sandbox_db no disponible: {exc}")
    return settings


@pytest.fixture
def ro_conn(settings):
    conn = psycopg.connect(settings.sandbox_ro_dsn, connect_timeout=2)
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def ddl_conn(settings):
    conn = psycopg.connect(settings.sandbox_ddl_dsn, connect_timeout=2)
    try:
        yield conn
    finally:
        conn.close()


def _pg_catalog_functions(conn, name: str) -> list[tuple[int, str]]:
    rows = conn.execute(
        "SELECT p.oid, pg_get_function_identity_arguments(p.oid)"
        " FROM pg_proc p"
        " JOIN pg_namespace n ON n.oid = p.pronamespace"
        " WHERE n.nspname = 'pg_catalog' AND p.proname = %s"
        " ORDER BY p.oid",
        (name,),
    ).fetchall()
    if not rows:
        pytest.fail(f"pg_catalog.{name} does not exist in this PostgreSQL")
    return [(int(oid), str(args)) for oid, args in rows]


def _assert_execute_revoked(conn, label: str, oid: int) -> None:
    row = conn.execute(
        "SELECT has_function_privilege(current_user, %s, 'EXECUTE')", (oid,)
    ).fetchone()
    assert row is not None
    assert row[0] is False, f"{label} is executable by sandbox_ro"


def _sentinel_alive(ddl_conn) -> None:
    row = ddl_conn.execute("SELECT 1").fetchone()
    assert row is not None
    assert row[0] == 1, "sentinel backend did not survive the revoked call"


def test_query_to_xml_execute_revoked(ro_conn, ddl_conn) -> None:
    functions = _pg_catalog_functions(ro_conn, "query_to_xml")
    assert len(functions) == 1
    oid, _signature = functions[0]
    _assert_execute_revoked(ro_conn, "query_to_xml", oid)

    with pytest.raises(psycopg.errors.InsufficientPrivilege) as excinfo:
        ro_conn.execute(
            "SELECT query_to_xml("
            "'SELECT pg_cancel_backend(pid) FROM pg_stat_activity"
            " WHERE pid <> pg_backend_pid()', true, false, '')"
        )
    assert SECRET_EMAIL not in str(excinfo.value)
    ro_conn.rollback()
    _sentinel_alive(ddl_conn)

    with pytest.raises(psycopg.errors.InsufficientPrivilege) as excinfo:
        ro_conn.execute(
            "SELECT query_to_xml('SELECT email FROM customers LIMIT 1', true, false, '')"
        )
    assert SECRET_EMAIL not in str(excinfo.value)
    ro_conn.rollback()
    _sentinel_alive(ddl_conn)


def test_table_to_xml_execute_revoked(ro_conn, ddl_conn) -> None:
    functions = _pg_catalog_functions(ro_conn, "table_to_xml")
    assert len(functions) == 1
    oid, _signature = functions[0]
    _assert_execute_revoked(ro_conn, "table_to_xml", oid)

    with pytest.raises(psycopg.errors.InsufficientPrivilege) as excinfo:
        ro_conn.execute("SELECT table_to_xml('customers'::regclass, true, false, '')")
    assert SECRET_EMAIL not in str(excinfo.value)
    ro_conn.rollback()
    _sentinel_alive(ddl_conn)


def test_ts_stat_execute_revoked(ro_conn, ddl_conn) -> None:
    functions = _pg_catalog_functions(ro_conn, "ts_stat")
    assert len(functions) >= 1

    for oid, signature in functions:
        _assert_execute_revoked(ro_conn, f"ts_stat({signature})", oid)

        if "weights" in signature:
            sql = (
                "SELECT ts_stat("
                "'SELECT to_tsvector(''simple'', email) FROM customers', '{0.1}')"
            )
        else:
            sql = "SELECT ts_stat('SELECT to_tsvector(''simple'', email) FROM customers')"

        with pytest.raises(psycopg.errors.InsufficientPrivilege) as excinfo:
            ro_conn.execute(sql)
        assert SECRET_EMAIL not in str(excinfo.value)
        ro_conn.rollback()
        _sentinel_alive(ddl_conn)


def test_sandbox_membership_is_inherit_false(settings, ddl_conn) -> None:
    row = ddl_conn.execute(
        "SELECT am.inherit_option"
        " FROM pg_auth_members am"
        " JOIN pg_roles granted_role ON granted_role.oid = am.roleid"
        " JOIN pg_roles member_role ON member_role.oid = am.member"
        " WHERE granted_role.rolname = 'sandbox_ro'"
        " AND member_role.rolname = 'sandbox_ddl'"
    ).fetchone()
    assert row is not None, "sandbox_ddl is not a member of sandbox_ro"
    assert row[0] is False

    with psycopg.connect(settings.sandbox_ddl_dsn, connect_timeout=2) as conn:
        conn.execute("SET LOCAL ROLE sandbox_ro")
        current = conn.execute("SELECT current_user").fetchone()
    assert current == ("sandbox_ro",)
