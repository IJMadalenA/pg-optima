"""Health endpoint must report the sandbox as down when either pool is down."""

import pytest
from django.test import Client, override_settings

from pg_optima.config.env import Settings
from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor

pytestmark = [pytest.mark.integration, pytest.mark.django_db]

UNREACHABLE_DDL_DSN = "postgresql://sandbox_ddl:bad@127.0.0.1:1/sandbox"


@pytest.fixture
def executor_with_unreachable_ddl():
    settings = Settings(_env_file=None, sandbox_ddl_dsn=UNREACHABLE_DDL_DSN)
    executor = PostgresSandboxExecutor(settings)
    try:
        yield executor
    finally:
        executor.close()


def test_ping_false_when_ddl_pool_unreachable(executor_with_unreachable_ddl) -> None:
    assert executor_with_unreachable_ddl.ping(timeout_s=0.3) is False


def test_health_503_when_ddl_pool_unreachable(executor_with_unreachable_ddl) -> None:
    with override_settings(PGOPTIMA_EXECUTOR_FACTORY=lambda: executor_with_unreachable_ddl):
        response = Client().get("/api/v1/health")

    assert response.status_code == 503, response.content[:400]
    assert response.json()["sandbox_db"] == "error"
