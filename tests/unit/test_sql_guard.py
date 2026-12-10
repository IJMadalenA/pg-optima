"""Unit tests for `pg_optima.core.sql_guard` (phase 1, Task 2)."""

import pytest

from pg_optima.core.contracts import FailureCode, RouteDecision
from pg_optima.core.sql_guard import validate_input_sql, validate_proposed_indexes


@pytest.mark.parametrize("sql", ["", "   \n\t", "-- nada"])
def test_empty_whitespace_or_comment_only_sql_rejected(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is False
    assert result.failure_code is FailureCode.SYNTAX_ERROR


def test_empty_sql_rejected() -> None:
    result = validate_input_sql("")

    assert result.ok is False
    assert result.failure_code is FailureCode.SYNTAX_ERROR


def test_whitespace_only_sql_rejected() -> None:
    result = validate_input_sql("   \n\t")

    assert result.ok is False
    assert result.failure_code is FailureCode.SYNTAX_ERROR


def test_comment_only_sql_rejected() -> None:
    result = validate_input_sql("-- nada")

    assert result.ok is False
    assert result.failure_code is FailureCode.SYNTAX_ERROR


def test_multiple_statements_rejected() -> None:
    result = validate_input_sql("SELECT 1; SELECT 2")

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM orders",
        "UPDATE orders SET status = 'x'",
        "INSERT INTO orders (id) VALUES (1)",
        "DROP TABLE orders",
        "ALTER TABLE orders ADD COLUMN x int",
        "COPY orders TO STDOUT",
        "BEGIN",
        "COMMIT",
        "SET work_mem = '1MB'",
        "TRUNCATE orders",
    ],
)
def test_non_select_root_rejected(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_data_modifying_cte_rejected() -> None:
    result = validate_input_sql("WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d")

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_select_into_rejected() -> None:
    result = validate_input_sql("SELECT * INTO backup_orders FROM orders")

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM orders FOR UPDATE",
        "SELECT * FROM orders FOR SHARE",
        "SELECT * FROM orders FOR NO KEY UPDATE",
    ],
)
def test_row_locks_rejected(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT pg_sleep(1)",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT pg_terminate_backend(123)",
        "SELECT * FROM dblink('x', 'y') AS t(a int)",
        "SELECT lo_import('/etc/passwd')",
        "SELECT lo_export(123, '/tmp/x')",
        "SELECT pg_catalog.pg_read_file('/etc/passwd')",
    ],
)
def test_prohibited_functions_rejected(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_syntax_error_rejected() -> None:
    result = validate_input_sql("SELECT FROM WHERE")

    assert result.ok is False
    assert result.failure_code is FailureCode.SYNTAX_ERROR


def test_valid_select_ok() -> None:
    result = validate_input_sql(
        "SELECT o.id FROM orders o JOIN customers c ON c.id = o.customer_id"
    )

    assert result.ok is True
    assert result.failure_code is None
    assert result.tables == ["customers", "orders"]


def test_tables_sorted_and_deduplicated() -> None:
    result = validate_input_sql("SELECT * FROM orders o JOIN orders o2 ON o.id = o2.id")

    assert result.ok is True
    assert result.tables == ["orders"]


def test_cte_aliases_excluded_from_tables() -> None:
    result = validate_input_sql(
        "WITH recent AS (SELECT * FROM orders) SELECT * FROM recent JOIN customers c ON true"
    )

    assert result.ok is True
    assert result.tables == ["customers", "orders"]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT id FROM orders ORDER BY id LIMIT 10",
        "SELECT id FROM orders UNION SELECT id FROM customers ORDER BY id LIMIT 10",
    ],
)
def test_top_level_order_by_and_limit_flags(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is True
    assert result.has_top_level_order_by is True
    assert result.has_limit_without_order is False


def test_limit_without_order_flag() -> None:
    result = validate_input_sql("SELECT id FROM orders LIMIT 10")

    assert result.ok is True
    assert result.has_top_level_order_by is False
    assert result.has_limit_without_order is True


def test_nested_order_by_is_not_top_level() -> None:
    result = validate_input_sql("SELECT * FROM (SELECT id FROM orders ORDER BY id) t")

    assert result.ok is True
    assert result.has_top_level_order_by is False
    assert result.has_limit_without_order is False


def test_root_limit_with_nested_order_is_limit_without_order() -> None:
    result = validate_input_sql("SELECT * FROM (SELECT id FROM orders ORDER BY id) t LIMIT 5")

    assert result.ok is True
    assert result.has_top_level_order_by is False
    assert result.has_limit_without_order is True


def test_rewrite_only_route_accepts_empty_index_list() -> None:
    result = validate_proposed_indexes([], {"orders"}, RouteDecision.REWRITE_ONLY)

    assert result.ok is True
    assert result.failure_code is None


def test_rewrite_only_route_rejects_any_index() -> None:
    result = validate_proposed_indexes(
        ["CREATE INDEX idx_orders_status ON orders (status)"],
        {"orders"},
        RouteDecision.REWRITE_ONLY,
    )

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_more_than_two_indexes_rejected() -> None:
    result = validate_proposed_indexes(
        [
            "CREATE INDEX idx_orders_status ON orders (status)",
            "CREATE INDEX idx_orders_customer_id ON orders (customer_id)",
            "CREATE INDEX idx_orders_id ON orders (id)",
        ],
        {"orders"},
        RouteDecision.INDEX_ADVISORY,
    )

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_two_indexes_are_allowed() -> None:
    result = validate_proposed_indexes(
        [
            "CREATE INDEX idx_orders_status ON orders (status)",
            "CREATE INDEX idx_customers_email ON customers (email)",
        ],
        {"customers", "orders"},
        RouteDecision.INDEX_ADVISORY,
    )

    assert result.ok is True


def test_valid_create_index_ok() -> None:
    result = validate_proposed_indexes(
        ["CREATE INDEX idx_orders_status ON orders (status)"],
        {"orders"},
        RouteDecision.INDEX_ADVISORY,
    )

    assert result.ok is True
    assert result.failure_code is None


def test_valid_create_unique_index_ok() -> None:
    result = validate_proposed_indexes(
        ["CREATE UNIQUE INDEX idx_customers_email ON customers (email)"],
        {"customers"},
        RouteDecision.INDEX_ADVISORY,
    )

    assert result.ok is True


def test_partial_index_ok() -> None:
    result = validate_proposed_indexes(
        ["CREATE INDEX idx_orders_paid ON orders (status) WHERE status = 'paid'"],
        {"orders"},
        RouteDecision.INDEX_ADVISORY,
    )

    assert result.ok is True


def test_concurrently_rejected() -> None:
    result = validate_proposed_indexes(
        ["CREATE INDEX CONCURRENTLY idx_orders_status ON orders (status)"],
        {"orders"},
        RouteDecision.INDEX_ADVISORY,
    )

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_if_not_exists_rejected() -> None:
    result = validate_proposed_indexes(
        ["CREATE INDEX IF NOT EXISTS idx_orders_status ON orders (status)"],
        {"orders"},
        RouteDecision.INDEX_ADVISORY,
    )

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_index_on_disallowed_table_rejected() -> None:
    result = validate_proposed_indexes(
        ["CREATE INDEX idx_secret ON secret_table (id)"],
        {"orders"},
        RouteDecision.INDEX_ADVISORY,
    )

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_non_index_statement_rejected() -> None:
    result = validate_proposed_indexes(
        ["DROP INDEX idx_orders_status"],
        {"orders"},
        RouteDecision.INDEX_ADVISORY,
    )

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_expression_index_rejected() -> None:
    result = validate_proposed_indexes(
        ["CREATE INDEX idx_orders_lower_status ON orders (lower(status))"],
        {"orders"},
        RouteDecision.INDEX_ADVISORY,
    )

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_index_guard_leaves_tables_and_flags_default() -> None:
    result = validate_proposed_indexes(
        ["CREATE INDEX idx_orders_status ON orders (status)"],
        {"orders"},
        RouteDecision.INDEX_ADVISORY,
    )

    assert result.ok is True
    assert result.tables == []
    assert result.has_top_level_order_by is False
    assert result.has_limit_without_order is False


def test_index_syntax_error_rejected() -> None:
    result = validate_proposed_indexes(["CREATE INDEX"], {"orders"}, RouteDecision.INDEX_ADVISORY)

    assert result.ok is False
    assert result.failure_code is FailureCode.SYNTAX_ERROR


@pytest.mark.parametrize("sql", ["/*", "'", '"'])
def test_tokenizer_errors_are_syntax_errors(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is False
    assert result.failure_code is FailureCode.SYNTAX_ERROR


def test_index_tokenizer_error_is_syntax_error() -> None:
    result = validate_proposed_indexes(["'"], {"t"}, RouteDecision.INDEX_ADVISORY)

    assert result.ok is False
    assert result.failure_code is FailureCode.SYNTAX_ERROR


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM (SELECT * FROM t FOR UPDATE) x",
        "WITH x AS (SELECT * FROM t FOR UPDATE) SELECT * FROM x",
        "SELECT 1 UNION SELECT 2 FOR UPDATE",
        "SELECT * FROM t WHERE x = (SELECT 1 FOR UPDATE)",
    ],
)
def test_nested_row_locks_rejected(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM (SELECT * INTO new_table FROM t) x",
        "WITH x AS (SELECT * INTO new_table FROM t) SELECT * FROM x",
    ],
)
def test_nested_select_into_rejected(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION
    assert "new_table" not in result.tables


def test_subquery_alias_excluded_from_tables() -> None:
    result = validate_input_sql("SELECT * FROM (SELECT * FROM orders) x")

    assert result.ok is True
    assert result.tables == ["orders"]


@pytest.mark.parametrize(
    "index",
    [
        "CREATE INDEX i ON t ((a + 1))",
        "CREATE INDEX i ON t ((a || b))",
    ],
)
def test_expression_indexes_without_functions_rejected(index: str) -> None:
    result = validate_proposed_indexes([index], {"t"}, RouteDecision.INDEX_ADVISORY)

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


@pytest.mark.parametrize("sql", ["  SELECT 1", "select 1"])
def test_leading_whitespace_and_lowercase_select_are_valid(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is True


def test_count_star_query_is_valid() -> None:
    result = validate_input_sql("SELECT count(*) FROM t")

    assert result.ok is True
    assert result.tables == ["t"]


@pytest.mark.parametrize("sql", ["SELECT 1", "CREATE TABLE x (a int)"])
def test_index_guard_rejects_non_create_index_statements(sql: str) -> None:
    result = validate_proposed_indexes([sql], {"t"}, RouteDecision.INDEX_ADVISORY)

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_index_guard_rejects_multiple_statements_in_one_string() -> None:
    result = validate_proposed_indexes(
        ["CREATE INDEX a ON t (x); CREATE INDEX b ON t (y)"],
        {"t"},
        RouteDecision.INDEX_ADVISORY,
    )

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT PG_SLEEP(1)",
        "SELECT Pg_Catalog.Pg_Read_File('/x')",
    ],
)
def test_prohibited_functions_are_case_insensitive(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_nul_byte_rejected() -> None:
    result = validate_input_sql("SELECT 1\x00")

    assert result.ok is False
    assert result.failure_code is FailureCode.SYNTAX_ERROR
    assert "NUL" in result.detail


def test_trailing_semicolon_followed_by_comment_is_accepted() -> None:
    result = validate_input_sql("SELECT 1; -- nota")

    assert result.ok is True
    assert result.failure_code is None


def test_parenthesized_select_root_is_unwrapped() -> None:
    result = validate_input_sql("(SELECT id FROM orders)")

    assert result.ok is True
    assert result.failure_code is None
    assert result.tables == ["orders"]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT setval('orders_id_seq', 1, false)",
        "SELECT pg_catalog.setval('orders_id_seq', 1, false)",
        "SELECT nextval('orders_id_seq')",
        "SELECT pg_catalog.nextval('orders_id_seq')",
        "SELECT pg_cancel_backend(123)",
        "SELECT pg_terminate_backend(123)",
        "SELECT set_config('work_mem', '4MB', false)",
        "SELECT pg_catalog.set_config('work_mem', '4MB', false)",
        "SELECT pg_advisory_lock(42)",
        "SELECT pg_advisory_unlock(42)",
        "SELECT pg_advisory_xact_lock(42)",
        "SELECT pg_try_advisory_lock(42)",
        "SELECT pg_try_advisory_xact_lock(42)",
        "SELECT pg_catalog.pg_advisory_lock(42)",
        "SELECT pg_read_binary_file('/etc/passwd')",
        "SELECT pg_ls_dir('/tmp')",
        "SELECT pg_stat_file('/tmp/x')",
        "SELECT pg_sleep_for('1 second')",
        "SELECT pg_sleep_until('2030-01-01')",
        "SELECT pg_reload_conf()",
        "SELECT pg_rotate_logfile()",
        "SELECT dblink_connect('conn')",
        "SELECT dblink_exec('conn', 'SELECT 1')",
    ],
)
def test_extended_prohibited_functions_rejected(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT id FROM orders LIMIT 5",
        "SELECT id FROM orders LIMIT ALL",
        "SELECT id FROM orders LIMIT NULL",
        "SELECT id FROM orders FETCH FIRST 5 ROWS ONLY",
    ],
)
def test_limit_without_top_level_order_needs_order(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is True
    assert result.has_top_level_order_by is False
    assert result.has_limit_without_order is True


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT id FROM orders ORDER BY id LIMIT 5",
        "SELECT id FROM orders ORDER BY id LIMIT ALL",
        "SELECT id FROM orders ORDER BY id LIMIT NULL",
        "SELECT id FROM orders ORDER BY id FETCH FIRST 5 ROWS ONLY",
    ],
)
def test_limit_with_top_level_order_does_not_need_order(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is True
    assert result.has_top_level_order_by is True
    assert result.has_limit_without_order is False


def test_sibling_scope_cte_does_not_hide_real_table() -> None:
    sql = (
        "SELECT id FROM customers "
        "UNION ALL "
        "SELECT id FROM (WITH customers AS (SELECT 1 AS id) SELECT id FROM customers) AS x"
    )
    result = validate_input_sql(sql)

    assert result.ok is True
    assert result.tables == ["customers"]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT query_to_xml('SELECT set_config(''work_mem'',''1GB'',false)', true, false, '')",
        "SELECT pg_catalog.query_to_xml('SELECT 1', true, false, '')",
        "SELECT query_to_xml_and_xmlschema('SELECT 1', true, false, '')",
        "SELECT pg_catalog.query_to_xml_and_xmlschema('SELECT 1', true, false, '')",
        "SELECT query_to_xmlschema('SELECT 1', true, false, '')",
        "SELECT table_to_xml('orders', true, false, '')",
        "SELECT table_to_xml_and_xmlschema('orders', true, false, '')",
        "SELECT table_to_xmlschema('orders', true, false, '')",
        "SELECT cursor_to_xml('c', 10, true, false, '')",
        "SELECT cursor_to_xmlschema('c', 10, true, false, '')",
        "SELECT schema_to_xml('public', true, false, '')",
        "SELECT schema_to_xml_and_xmlschema('public', true, false, '')",
        "SELECT schema_to_xmlschema('public', true, false, '')",
        "SELECT database_to_xml(true, false, '')",
        "SELECT database_to_xml_and_xmlschema(true, false, '')",
        "SELECT database_to_xmlschema(true, false, '')",
    ],
)
def test_xml_executor_functions_rejected(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT pg_advisory_lock(42)",
        "SELECT pg_advisory_lock_shared(42)",
        "SELECT pg_advisory_unlock(42)",
        "SELECT pg_advisory_unlock_shared(42)",
        "SELECT pg_advisory_unlock_all()",
        "SELECT pg_advisory_xact_lock(42)",
        "SELECT pg_advisory_xact_lock_shared(42)",
        "SELECT pg_try_advisory_lock(42)",
        "SELECT pg_try_advisory_lock_shared(42)",
        "SELECT pg_try_advisory_xact_lock(42)",
        "SELECT pg_try_advisory_xact_lock_shared(42)",
    ],
)
def test_all_advisory_lock_variants_rejected(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT ts_stat('SELECT to_tsvector(''simple'', ''hello'')')",
        "SELECT pg_catalog.ts_stat('SELECT 1')",
    ],
)
def test_ts_stat_function_rejected(sql: str) -> None:
    result = validate_input_sql(sql)

    assert result.ok is False
    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_table_refs_normalize_schema_and_case() -> None:
    bare = validate_input_sql("SELECT * FROM ORDERS")
    assert [(ref.schema, ref.name) for ref in bare.table_refs] == [("public", "orders")]

    qualified = validate_input_sql("SELECT * FROM PUBLIC.ORDERS")
    assert [(ref.schema, ref.name) for ref in qualified.table_refs] == [("public", "orders")]

    quoted = validate_input_sql('SELECT * FROM "Orders"')
    assert [(ref.schema, ref.name) for ref in quoted.table_refs] == [("public", "Orders")]


def test_index_table_identity_normalizes_unquoted_case() -> None:
    ok = validate_proposed_indexes(
        ["CREATE INDEX idx_orders_id ON ORDERS (id)"],
        {"orders"},
        RouteDecision.INDEX_ADVISORY,
    )
    assert ok.ok is True

    secret = validate_proposed_indexes(
        ["CREATE INDEX idx_secret_orders_id ON secret.orders (id)"],
        {"orders"},
        RouteDecision.INDEX_ADVISORY,
    )
    assert secret.ok is False
    assert secret.failure_code is FailureCode.POLICY_VIOLATION
