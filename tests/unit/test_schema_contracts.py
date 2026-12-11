"""Schema contract and Mermaid ERD tests (phase 6, task 5)."""

import re
from typing import Any

import pytest
from pydantic import ValidationError

from pg_optima.core import contracts
from pg_optima.features.dashboard import services

_QUOTED_OR_BARE = re.compile(r'"[^"]*"|\S+')


def _require(module: Any, name: str) -> Any:
    assert hasattr(module, name), f"{module.__name__}.{name} is missing"
    return getattr(module, name)


def _require_field(model: type[Any], field: str) -> None:
    assert field in model.model_fields, f"{model.__name__}.{field} is missing"


def _field(instance: Any, name: str) -> Any:
    assert hasattr(instance, name), f"{type(instance).__name__}.{name} is missing"
    return getattr(instance, name)


def _legacy_table_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "table_name": "orders",
        "estimated_rows": 200_000,
        "total_size_bytes": 1024,
        "columns": ["id", "status"],
        "indexes": ["orders_pkey"],
        "key_stats": ["status: n_distinct=5"],
    }
    payload.update(overrides)
    return payload


def _column_schema() -> Any:
    return _require(contracts, "ColumnSchema")


def _foreign_key_schema() -> Any:
    return _require(contracts, "ForeignKeySchema")


def _column(name: str, data_type: str, nullable: bool = False) -> Any:
    return _column_schema()(name=name, data_type=data_type, nullable=nullable)


def _foreign_key(
    name: str, columns: list[str], referenced_table: str, referenced_columns: list[str]
) -> Any:
    return _foreign_key_schema()(
        name=name,
        columns=columns,
        referenced_table=referenced_table,
        referenced_columns=referenced_columns,
    )


def _table(
    table_name: str,
    column_details: list[Any],
    foreign_keys: list[Any] | None = None,
    **overrides: Any,
) -> Any:
    _require_field(contracts.TableSchemaInfo, "column_details")
    _require_field(contracts.TableSchemaInfo, "foreign_keys")
    payload = _legacy_table_payload(
        table_name=table_name,
        columns=[column.name for column in column_details],
        indexes=[],
        key_stats=[],
        column_details=column_details,
        foreign_keys=foreign_keys or [],
    )
    payload.update(overrides)
    return contracts.TableSchemaInfo.model_validate(payload)


def _orders_snapshot() -> Any:
    customer_foreign_key = _foreign_key(
        name="orders_customer_id_fkey",
        columns=["customer_id"],
        referenced_table="customers",
        referenced_columns=["id"],
    )
    customers = _table(
        "customers",
        [
            _column("id", "bigint"),
            _column("email", "text"),
        ],
    )
    orders = _table(
        "orders",
        [
            _column("id", "bigint"),
            _column("customer_id", "bigint"),
            _column("total_amount", "numeric"),
        ],
        [customer_foreign_key],
    )
    return contracts.SchemaSnapshot(tables=[customers, orders])


def _sanitized_snapshot() -> Any:
    foreign_key = _foreign_key(
        name="order_items_customer_id_fkey",
        columns=["customer id"],
        referenced_table="customer profiles",
        referenced_columns=["id"],
    )
    profiles = _table(
        "customer profiles",
        [
            _column("id", "bigint"),
        ],
    )
    items = _table(
        "order items",
        [
            _column("id", "bigint"),
            _column("total amount", "numeric"),
            _column("customer id", "bigint"),
        ],
        [foreign_key],
    )
    return contracts.SchemaSnapshot(tables=[profiles, items])


def _tokens(line: str) -> list[str]:
    return _QUOTED_OR_BARE.findall(line)


def _table_blocks(source: str) -> dict[str, list[str]]:
    blocks: dict[str, list[str]] = {}
    current: str | None = None
    for raw_line in source.splitlines():
        line = raw_line.strip()
        if not line or line == "erDiagram":
            continue
        if current is None:
            if line.endswith("{"):
                current = line[:-1].strip()
                blocks[current] = []
            continue
        if line == "}":
            current = None
        else:
            blocks[current].append(line)
    return blocks


def _block_for(blocks: dict[str, list[str]], raw_name: str) -> list[str]:
    sanitized = raw_name.replace(" ", "_")
    quoted = f'"{raw_name}"'
    assert sanitized in blocks or quoted in blocks, (
        f"no Mermaid block for {raw_name!r}; blocks={sorted(blocks)}"
    )
    return blocks[sanitized] if sanitized in blocks else blocks[quoted]


def _attribute_lines(block: list[str], column: str) -> list[str]:
    candidates = {column, column.replace(" ", "_")}
    quoted = f'"{column}"'
    return [
        line
        for line in block
        if any(token in candidates for token in _tokens(line)) or quoted in line
    ]


def _has_type(line: str, data_type: str) -> bool:
    return any(token == data_type or token.startswith(f"{data_type}(") for token in _tokens(line))


def test_column_schema_defaults_to_no_default() -> None:
    column_schema = _column_schema()

    column = column_schema(name="id", data_type="bigint", nullable=False)

    assert column.name == "id"
    assert column.data_type == "bigint"
    assert column.nullable is False
    assert column.default is None


def test_column_schema_accepts_explicit_default() -> None:
    column_schema = _column_schema()

    column = column_schema(name="created_at", data_type="timestamp", nullable=True, default="now()")

    assert column.default == "now()"


def test_column_schema_rejects_extra_fields() -> None:
    column_schema = _column_schema()

    with pytest.raises(ValidationError):
        column_schema(name="id", data_type="bigint", nullable=False, unsupported=True)


def test_foreign_key_schema_preserves_columns_and_references() -> None:
    foreign_key_schema = _foreign_key_schema()

    foreign_key = foreign_key_schema(
        name="orders_customer_id_fkey",
        columns=["tenant_id", "customer_id"],
        referenced_table="customers",
        referenced_columns=["tenant_id", "id"],
    )

    assert foreign_key.name == "orders_customer_id_fkey"
    assert foreign_key.columns == ["tenant_id", "customer_id"]
    assert foreign_key.referenced_table == "customers"
    assert foreign_key.referenced_columns == ["tenant_id", "id"]


def test_foreign_key_schema_rejects_extra_fields() -> None:
    foreign_key_schema = _foreign_key_schema()

    with pytest.raises(ValidationError):
        foreign_key_schema(
            name="fk",
            columns=["customer_id"],
            referenced_table="customers",
            referenced_columns=["id"],
            unsupported=True,
        )


def test_table_schema_info_still_accepts_legacy_payload() -> None:
    model = contracts.TableSchemaInfo
    _require_field(model, "column_details")
    _require_field(model, "foreign_keys")

    table = model(**_legacy_table_payload())

    assert table.table_name == "orders"
    assert table.columns == ["id", "status"]
    assert _field(table, "column_details") == []
    assert _field(table, "foreign_keys") == []


def test_table_schema_info_default_collections_are_independent() -> None:
    model = contracts.TableSchemaInfo
    _require_field(model, "column_details")
    _require_field(model, "foreign_keys")

    first = model(**_legacy_table_payload())
    second = model(**_legacy_table_payload())

    assert _field(first, "column_details") is not _field(second, "column_details")
    assert _field(first, "foreign_keys") is not _field(second, "foreign_keys")
    _field(first, "column_details").append("sentinel")
    _field(first, "foreign_keys").append("sentinel")
    assert _field(second, "column_details") == []
    assert _field(second, "foreign_keys") == []


def test_table_schema_info_preserves_column_and_foreign_key_order() -> None:
    column_schema = _column_schema()
    foreign_key_schema = _foreign_key_schema()
    model = contracts.TableSchemaInfo
    _require_field(model, "column_details")
    _require_field(model, "foreign_keys")

    columns = [
        column_schema(name="status", data_type="text", nullable=False),
        column_schema(name="id", data_type="bigint", nullable=False),
    ]
    foreign_keys = [
        foreign_key_schema(
            name="orders_status_fkey",
            columns=["status"],
            referenced_table="statuses",
            referenced_columns=["id"],
        ),
        foreign_key_schema(
            name="orders_customer_id_fkey",
            columns=["customer_id"],
            referenced_table="customers",
            referenced_columns=["id"],
        ),
    ]

    table = model(**_legacy_table_payload(column_details=columns, foreign_keys=foreign_keys))

    assert [column.name for column in _field(table, "column_details")] == ["status", "id"]
    assert [foreign_key.name for foreign_key in _field(table, "foreign_keys")] == [
        "orders_status_fkey",
        "orders_customer_id_fkey",
    ]


def test_schema_mermaid_renders_each_table_with_columns_and_types() -> None:
    schema_mermaid = _require(services, "schema_mermaid")

    source = schema_mermaid(_orders_snapshot())

    assert isinstance(source, str)
    assert source.startswith("erDiagram")
    blocks = _table_blocks(source)
    assert "customers" in blocks
    assert "orders" in blocks
    for table_name, expected in (
        ("customers", [("id", "bigint"), ("email", "text")]),
        (
            "orders",
            [("id", "bigint"), ("customer_id", "bigint"), ("total_amount", "numeric")],
        ),
    ):
        for column, data_type in expected:
            lines = _attribute_lines(blocks[table_name], column)
            assert lines, f"no attribute line for {table_name}.{column}: {blocks[table_name]!r}"
            assert any(_has_type(line, data_type) for line in lines), (
                f"{table_name}.{column} is missing type {data_type}: {lines!r}"
            )


def test_schema_mermaid_renders_foreign_key_relationship() -> None:
    schema_mermaid = _require(services, "schema_mermaid")

    source = schema_mermaid(_orders_snapshot())

    relationship_lines = [line for line in source.splitlines() if "||--o{" in line]
    assert any(
        "customers" in line and "orders : customer_id" in line for line in relationship_lines
    ), f"missing customers ||--o{{ orders : customer_id; lines={relationship_lines!r}"


def test_schema_mermaid_sanitizes_identifiers_and_labels_deterministically() -> None:
    schema_mermaid = _require(services, "schema_mermaid")

    source = schema_mermaid(_sanitized_snapshot())

    blocks = _table_blocks(source)
    items = _block_for(blocks, "order items")
    _block_for(blocks, "customer profiles")
    assert re.search(r"(?m)^\s*order items\s*\{", source) is None
    assert re.search(r"(?m)^\s*customer profiles\s*\{", source) is None

    total_lines = _attribute_lines(items, "total amount")
    assert total_lines, f"missing total amount attribute: {items!r}"
    assert '"total amount"' in total_lines[0] or "total_amount" in total_lines[0]
    assert _has_type(total_lines[0], "numeric")

    relationship_lines = [line for line in source.splitlines() if "||--o{" in line]
    assert relationship_lines, "missing relationship line"
    relationship = relationship_lines[0]
    assert "customer_profiles" in relationship or '"customer profiles"' in relationship
    assert "order_items" in relationship or '"order items"' in relationship
    label = relationship.split(":", 1)[1].strip()
    assert label in {"customer_id", '"customer id"'}, f"unsafe relationship label: {label!r}"
    assert source.count('"') % 2 == 0, "unbalanced Mermaid quotes"
    assert schema_mermaid(_sanitized_snapshot()) == source


def test_schema_mermaid_empty_snapshot_renders_only_the_header() -> None:
    schema_mermaid = _require(services, "schema_mermaid")

    source = schema_mermaid(contracts.SchemaSnapshot(tables=[]))

    assert source.startswith("erDiagram")
    assert _table_blocks(source) == {}
