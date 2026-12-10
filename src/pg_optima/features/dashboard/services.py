"""Dashboard settings resolution."""

from django.db import OperationalError, ProgrammingError

from pg_optima.config.env import Settings, get_settings

from .models import SystemSettings


def effective_settings() -> Settings:
    base = get_settings()
    try:
        row = SystemSettings.objects.filter(pk=1).first()  # ty: ignore[missing-attribute]
    except (OperationalError, ProgrammingError):
        return base
    if row is None:
        return base
    return base.model_copy(
        update={
            "llm_router_model": row.router_model,
            "llm_diagnosis_model": row.diagnosis_model,
            "llm_synthesis_model": row.synthesis_model,
            "llm_base_url": row.llm_base_url,
            "max_iterations": row.max_iterations,
            "max_tokens_per_run": row.max_tokens_per_run,
            "max_cost_usd": row.max_cost_usd,
            "llm_timeout_s": row.llm_timeout_s,
            "run_timeout_s": row.run_timeout_s,
            "sandbox_statement_timeout_ms": row.sandbox_statement_timeout_ms,
            "sandbox_index_timeout_ms": row.sandbox_index_timeout_ms,
        }
    )
