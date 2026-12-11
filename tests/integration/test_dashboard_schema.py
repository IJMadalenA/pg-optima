"""Acceptance tests for Task 5: schema introspection, schema view and vendored Mermaid.

The executor and dashboard contracts are exercised against the real sandbox_db.
Task 5 APIs are guarded with ``hasattr`` preconditions so the RED run fails on
missing behavior with an assertion, never with an import or collection error.
"""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast
from uuid import uuid4

import psycopg
import pytest
from django.contrib.auth import get_user_model

from pg_optima.config.env import Settings
from pg_optima.core import contracts
from pg_optima.features.dashboard import services as dashboard_services
from pg_optima.features.dashboard import views as dashboard_views
from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

PUBLIC_TABLES = {"customers", "orders", "order_items", "products", "audit_events"}

REPO_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_TEMPLATES = REPO_ROOT / "src/pg_optima/features/dashboard/templates"
MERMAID_ASSET = (
    REPO_ROOT / "src/pg_optima/features/dashboard/static/dashboard/vendor/mermaid.min.js"
)

SELECTED_MARKERS = (
    r'<option[^>]*value="orders"[^>]*\bselected\b',
    r'<[^>]*\bclass="[^"]*\bselected\b[^"]*"[^>]*>[^<]*orders',
    r'<[^>]*\bdata-selected-table="orders"',
)


@pytest.fixture
def executor() -> Iterator[PostgresSandboxExecutor]:
    settings = Settings(_env_file=None)
    try:
        with psycopg.connect(settings.sandbox_ro_dsn, connect_timeout=2):
            pass
    except psycopg.Error as exc:
        pytest.fail(f"sandbox_db no disponible: {exc}")
    sandbox = PostgresSandboxExecutor(settings)
    try:
        yield sandbox
    finally:
        sandbox.close()


def _login(client: Any, *, is_staff: bool = True) -> None:
    user = get_user_model().objects.create_user(
        username=f"user-{uuid4().hex[:8]}",
        password="pw-test",
        is_staff=is_staff,
    )
    client.force_login(user)


def _body(response: Any) -> str:
    return response.content.decode()


def test_list_tables_returns_only_public_user_tables(executor: PostgresSandboxExecutor) -> None:
    assert hasattr(executor, "list_tables"), (
        "PostgresSandboxExecutor.list_tables() is not implemented"
    )

    tables = cast(Any, executor).list_tables()

    assert isinstance(tables, list)
    assert all(isinstance(table, str) for table in tables)
    assert set(tables) == PUBLIC_TABLES
    assert "seed_complete" not in tables
    assert len(tables) == len(set(tables))


def test_orders_introspection_exposes_column_details_and_foreign_keys(
    executor: PostgresSandboxExecutor,
) -> None:
    assert hasattr(contracts, "ColumnSchema"), "ColumnSchema is not implemented"
    column_schema = contracts.ColumnSchema

    orders = cast(Any, executor.introspect_tables(["orders"]).tables[0])

    assert "id bigint NOT NULL" in orders.columns
    assert hasattr(orders, "column_details"), "TableSchemaInfo.column_details is not implemented"
    assert hasattr(orders, "foreign_keys"), "TableSchemaInfo.foreign_keys is not implemented"
    details = {detail.name: detail for detail in orders.column_details}
    assert orders.column_details
    assert all(isinstance(detail, column_schema) for detail in orders.column_details)

    identifier = details["id"]
    assert identifier.data_type == "bigint"
    assert identifier.nullable is False
    assert identifier.default is not None
    assert identifier.default.strip() != ""

    customer = details["customer_id"]
    assert customer.data_type == "bigint"
    assert customer.nullable is False

    customer_fks = [fk for fk in orders.foreign_keys if list(fk.columns) == ["customer_id"]]
    assert customer_fks, "orders.customer_id foreign key is missing"
    assert customer_fks[0].referenced_table == "customers"
    assert list(customer_fks[0].referenced_columns) == ["id"]


def test_order_items_foreign_keys_cover_orders_and_products(
    executor: PostgresSandboxExecutor,
) -> None:
    assert hasattr(contracts, "ForeignKeySchema"), "ForeignKeySchema is not implemented"

    order_items = cast(Any, executor.introspect_tables(["order_items"]).tables[0])

    assert hasattr(order_items, "foreign_keys"), "TableSchemaInfo.foreign_keys is not implemented"
    assert {fk.referenced_table for fk in order_items.foreign_keys} == {"orders", "products"}
    by_local_column = {tuple(fk.columns): fk for fk in order_items.foreign_keys}
    assert by_local_column[("order_id",)].referenced_columns == ["id"]
    assert by_local_column[("product_id",)].referenced_columns == ["id"]


def test_schema_mermaid_renders_tables_and_customer_orders_relationship(
    executor: PostgresSandboxExecutor,
) -> None:
    assert hasattr(dashboard_services, "schema_mermaid"), "schema_mermaid() is not implemented"

    snapshot = executor.introspect_tables(["orders", "customers"])
    source = dashboard_services.schema_mermaid(snapshot)

    assert isinstance(source, str)
    assert "erDiagram" in source
    assert "orders" in source
    assert "customers" in source
    assert "customers ||--o{ orders : customer_id" in source


def test_schema_page_lists_tables_and_renders_local_mermaid(client: Any) -> None:
    _login(client)

    response = client.get("/dashboard/schema/")

    assert response.status_code == 200
    content = _body(response)
    for table in PUBLIC_TABLES:
        assert table in content
    assert "erDiagram" in content
    assert "/static/dashboard/vendor/mermaid.min.js" in content
    lower = content.lower()
    assert "cdn.jsdelivr" not in lower
    assert "unpkg" not in lower


def test_schema_page_selected_table_shows_columns_fk_indexes_and_marker(client: Any) -> None:
    _login(client)

    response = client.get("/dashboard/schema/?table=orders")

    assert response.status_code == 200
    content = _body(response)
    assert "bigint" in content
    assert "timestamp with time zone" in content
    assert "customer_id" in content
    assert "customers" in content
    assert "orders_pkey" in content
    assert any(
        re.search(marker, content, re.IGNORECASE | re.DOTALL) for marker in SELECTED_MARKERS
    ), "selected table is not marked in the rendered page"
    assert response.context is not None
    assert response.context.get("selected") == "orders"


def test_unknown_table_returns_page_with_message(client: Any) -> None:
    _login(client)

    response = client.get("/dashboard/schema/?table=missing")

    assert response.status_code == 200
    lower = _body(response).lower()
    assert "esquema" in lower
    assert any(
        phrase in lower
        for phrase in ("no existe", "no encontrada", "desconocida", "missing", "not found")
    )


def test_schema_page_degrades_when_sandbox_is_down(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _login(client)
    assert hasattr(dashboard_views, "executor_scope"), (
        "schema view must resolve executor_scope in views"
    )

    def _boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("sandbox down")

    monkeypatch.setattr(dashboard_views, "executor_scope", _boom)

    response = client.get("/dashboard/schema/")

    assert response.status_code == 200
    content = _body(response)
    assert "esquema" in content.lower()
    context = response.context
    has_error_element = 'class="dashboard-error"' in content
    has_error_message = context is not None and (
        bool(context.get("schema_error"))
        or any(message.level_tag == "error" for message in (context.get("messages") or []))
    )
    assert has_error_element or has_error_message, "no degraded/error message rendered"


def test_vendored_mermaid_asset_is_present_and_templates_have_no_cdn() -> None:
    assert MERMAID_ASSET.is_file(), f"missing vendored asset: {MERMAID_ASSET}"
    assert MERMAID_ASSET.stat().st_size > 100_000
    content = MERMAID_ASSET.read_text(encoding="utf-8", errors="ignore")
    assert "mermaid" in content.lower()

    templates = sorted(DASHBOARD_TEMPLATES.rglob("*.html"))
    assert templates
    for template in templates:
        text = template.read_text(encoding="utf-8", errors="ignore").lower()
        assert "cdn.jsdelivr" not in text, template
        assert "unpkg" not in text, template


def test_anonymous_schema_page_redirects_to_admin_login(client: Any) -> None:
    response = client.get("/dashboard/schema/")

    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]


def test_non_staff_cannot_open_schema_page(client: Any) -> None:
    _login(client, is_staff=False)

    response = client.get("/dashboard/schema/")

    assert response.status_code in (302, 403)
