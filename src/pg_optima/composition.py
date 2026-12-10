"""Explicit composition of provider, executor, repository and orchestrator."""

from collections.abc import Generator
from contextlib import contextmanager

from django.conf import settings as django_settings

from pg_optima.config.env import Settings
from pg_optima.features.audit_sql.repository import DjangoAuditRepository
from pg_optima.features.audit_sql.service import AuditOrchestrator
from pg_optima.infra.llm.openai_compat import OpenAICompatibleProvider
from pg_optima.infra.llm.pricing import UnknownModelError, get_price
from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor


class ConfigError(RuntimeError):
    """Raised when the composition cannot build a usable component."""


def build_provider(settings: Settings) -> OpenAICompatibleProvider:
    if settings.llm_api_key is None:
        raise ConfigError("LLM provider is not configured: PGOPTIMA_LLM_API_KEY is not set")
    try:
        get_price(settings.llm_router_model)
        get_price(settings.llm_diagnosis_model)
        get_price(settings.llm_synthesis_model)
    except UnknownModelError as exc:
        raise ConfigError(str(exc)) from None
    return OpenAICompatibleProvider(settings)


def build_executor(settings: Settings) -> PostgresSandboxExecutor:
    return PostgresSandboxExecutor(settings)


def build_repository() -> DjangoAuditRepository:
    return DjangoAuditRepository()


def build_orchestrator(
    settings: Settings,
    *,
    provider: OpenAICompatibleProvider,
    executor: PostgresSandboxExecutor,
    repository: DjangoAuditRepository,
) -> AuditOrchestrator:
    return AuditOrchestrator(provider, executor, repository, settings)


def _close(resource: object) -> None:
    close = getattr(resource, "close", None)
    if close is not None:
        close()


@contextmanager
def orchestrator_scope() -> Generator[AuditOrchestrator]:
    factory = getattr(django_settings, "PGOPTIMA_ORCHESTRATOR_FACTORY", None)
    if factory is not None:
        yield factory()
        return

    from pg_optima.features.dashboard.services import effective_settings

    settings = effective_settings()
    provider = build_provider(settings)
    executor: PostgresSandboxExecutor | None = None
    try:
        executor = build_executor(settings)
        yield build_orchestrator(
            settings,
            provider=provider,
            executor=executor,
            repository=build_repository(),
        )
    finally:
        if executor is not None:
            _close(executor)
        _close(provider)


@contextmanager
def executor_scope() -> Generator[PostgresSandboxExecutor]:
    factory = getattr(django_settings, "PGOPTIMA_EXECUTOR_FACTORY", None)
    if factory is not None:
        yield factory()
        return

    from pg_optima.features.dashboard.services import effective_settings

    executor = build_executor(effective_settings())
    try:
        yield executor
    finally:
        _close(executor)
