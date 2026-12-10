import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.optimizer.scope import traverse_scope

from pg_optima.core.contracts import FailureCode, GuardResult, RouteDecision, TableRef

_PROHIBITED_FUNCTIONS = frozenset(
    {
        "pg_sleep",
        "pg_sleep_for",
        "pg_sleep_until",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "pg_rotate_logfile",
        "setval",
        "nextval",
        "set_config",
        "pg_advisory_lock",
        "pg_advisory_unlock",
        "pg_advisory_xact_lock",
        "pg_try_advisory_lock",
        "pg_try_advisory_xact_lock",
        "dblink",
        "dblink_connect",
        "dblink_exec",
        "lo_import",
        "lo_export",
        "query_to_xml",
        "query_to_xml_and_xmlschema",
        "query_to_xmlschema",
        "table_to_xml",
        "table_to_xml_and_xmlschema",
        "table_to_xmlschema",
        "cursor_to_xml",
        "cursor_to_xmlschema",
        "schema_to_xml",
        "schema_to_xml_and_xmlschema",
        "schema_to_xmlschema",
        "database_to_xml",
        "database_to_xml_and_xmlschema",
        "database_to_xmlschema",
        "ts_stat",
        "pg_advisory_lock_shared",
        "pg_advisory_unlock_shared",
        "pg_advisory_unlock_all",
        "pg_advisory_xact_lock_shared",
        "pg_try_advisory_lock_shared",
        "pg_try_advisory_xact_lock_shared",
    }
)
_ALLOWED_ROOT_KEYWORDS = frozenset({"SELECT", "WITH"})
_DML_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Merge)
_LEADING_KEYWORD = re.compile(r"^\s*([A-Za-z]+)")


def _policy_violation(detail: str) -> GuardResult:
    return GuardResult(
        ok=False,
        failure_code=FailureCode.POLICY_VIOLATION,
        detail=detail,
    )


def _syntax_error(detail: str) -> GuardResult:
    return GuardResult(
        ok=False,
        failure_code=FailureCode.SYNTAX_ERROR,
        detail=detail,
    )


def _parse_statements(sql: str) -> list[exp.Expr]:
    parsed = sqlglot.parse(sql, read="postgres")
    return [
        statement
        for statement in parsed
        if statement is not None and not isinstance(statement, exp.Semicolon)
    ]


def _normalize_identifier(identifier: exp.Identifier | None) -> str:
    if identifier is None or not identifier.name:
        return ""
    return identifier.name if identifier.quoted else identifier.name.lower()


def _table_ref(table: exp.Table) -> TableRef:
    schema = _normalize_identifier(table.args.get("db")) or "public"
    name = _normalize_identifier(table.args.get("this")) or table.name
    return TableRef(schema=schema, name=name)


def validate_input_sql(sql: str) -> GuardResult:
    if "\x00" in sql:
        return _syntax_error("NUL byte is not allowed in SQL")
    keyword_match = _LEADING_KEYWORD.match(sql)
    if keyword_match and keyword_match.group(1).upper() not in _ALLOWED_ROOT_KEYWORDS:
        return _policy_violation("only SELECT statements are allowed")

    try:
        statements = _parse_statements(sql)
    except SqlglotError as exc:
        return _syntax_error(str(exc))

    if not statements:
        return _syntax_error("empty SQL input")

    if len(statements) > 1:
        return _policy_violation("multiple statements are not allowed")

    root = statements[0]
    if isinstance(root, exp.Subquery):
        root = root.this
    if not isinstance(root, (exp.Select, exp.SetOperation)):
        return _policy_violation("root statement must be a SELECT or a set operation")

    for node in root.walk():
        if node.args.get("locks"):
            return _policy_violation("row locking clauses are not allowed")
        if isinstance(node, exp.Select) and node.args.get("into"):
            return _policy_violation("SELECT INTO is not allowed")
        if isinstance(node, exp.Func):
            function_name = node.name.lower().rsplit(".", 1)[-1]
            if function_name in _PROHIBITED_FUNCTIONS:
                return _policy_violation(f"prohibited function: {function_name}")
        if isinstance(node, _DML_NODES):
            return _policy_violation("data-modifying statements are not allowed")

    try:
        refs_by_key: dict[tuple[str, str], TableRef] = {}
        for scope in traverse_scope(root):
            for table in scope.tables:
                # CTE and derived-table references are Table nodes whose source is a Scope.
                if not table.name or scope.sources.get(table.alias_or_name) is not table:
                    continue
                ref = _table_ref(table)
                refs_by_key[(ref.schema, ref.name)] = ref
    except SqlglotError:
        return _syntax_error("unable to resolve table scopes")

    table_refs = [refs_by_key[key] for key in sorted(refs_by_key)]
    tables = sorted({ref.name for ref in table_refs})

    has_top_level_order_by = bool(root.args.get("order"))
    has_limit_without_order = bool(root.args.get("limit")) and not has_top_level_order_by

    return GuardResult(
        ok=True,
        tables=tables,
        table_refs=table_refs,
        has_top_level_order_by=has_top_level_order_by,
        has_limit_without_order=has_limit_without_order,
    )


def validate_proposed_indexes(
    indexes: list[str],
    allowed_tables: set[str],
    route: RouteDecision,
    allowed_refs: set[tuple[str, str]] | None = None,
) -> GuardResult:
    if not indexes:
        return GuardResult(ok=True)

    if route is not RouteDecision.INDEX_ADVISORY:
        return _policy_violation("indexes are only allowed on the index_advisory route")

    if len(indexes) > 2:
        return _policy_violation("at most two indexes are allowed")

    for sql in indexes:
        try:
            statements = _parse_statements(sql)
        except SqlglotError as exc:
            return _syntax_error(str(exc))

        if len(statements) != 1:
            return _policy_violation("exactly one CREATE INDEX statement is required")

        statement = statements[0]
        if not isinstance(statement, exp.Create) or statement.args.get("kind") != "INDEX":
            return _policy_violation("only CREATE INDEX statements are allowed")

        if statement.args.get("concurrently"):
            return _policy_violation("CREATE INDEX CONCURRENTLY is not allowed")

        if statement.args.get("exists"):
            return _policy_violation("CREATE INDEX IF NOT EXISTS is not allowed")

        tables = list(statement.find_all(exp.Table))
        if len(tables) != 1:
            return _policy_violation("an index must target exactly one table")

        ref = _table_ref(tables[0])
        if ref.schema in {"pg_catalog", "information_schema"}:
            return _policy_violation(f"table not allowed: {ref.schema}.{ref.name}")
        if allowed_refs is not None:
            if (ref.schema, ref.name) not in allowed_refs:
                return _policy_violation(f"table not allowed: {ref.schema}.{ref.name}")
        elif ref.schema != "public" or ref.name not in allowed_tables:
            return _policy_violation(f"table not allowed: {ref.schema}.{ref.name}")

        if any(isinstance(node, exp.Func) for node in statement.walk()):
            return _policy_violation("index expressions are not allowed")

        index = statement.this
        params = index.args.get("params") if isinstance(index, exp.Index) else None
        key_columns = params.args.get("columns") if params is not None else None
        if not key_columns:
            return _policy_violation("an index must define at least one key column")
        for key in key_columns:
            if not isinstance(key.this if isinstance(key, exp.Ordered) else key, exp.Column):
                return _policy_violation("index keys must be plain columns")

    return GuardResult(ok=True)
