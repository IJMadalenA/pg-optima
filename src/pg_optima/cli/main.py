import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer

from pg_optima.evals.runner import (
    DatasetError,
    EvalReport,
    evaluate_cases,
    load_cases,
    report_to_dict,
    run_fake_dataset,
)

app = typer.Typer(no_args_is_help=True)

_REPORT_META_KEYS = {"dataset", "provider", "total", "passed", "failed", "errors", "cases"}


def _ensure_django() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pg_optima.config.settings")
    import django

    django.setup()


def _fail(message: str, exit_code: int) -> NoReturn:
    typer.echo(f"error: {message}", err=True)
    raise typer.Exit(exit_code)


def _load_dataset(path: Path, *, strict: bool) -> list[Any]:
    try:
        return load_cases(path, strict=strict)
    except DatasetError as exc:
        _fail(f"invalid dataset: {exc}", 2)


def _report_payload(report: EvalReport) -> dict[str, Any]:
    payload = report_to_dict(report)
    metrics = {key: value for key, value in payload.items() if key not in _REPORT_META_KEYS}
    return {
        "dataset": payload["dataset"],
        "total": payload["total"],
        "passed": payload["passed"],
        "failed": payload["failed"],
        "provider": payload["provider"],
        "metrics": metrics,
        "errors": payload["errors"],
        "cases": payload["cases"],
    }


def _run_fake_eval(dataset: Path) -> EvalReport:
    cases = _load_dataset(dataset, strict=True)
    _ensure_django()
    from pg_optima.config.env import get_settings
    from pg_optima.features.audit_sql.repository import DjangoAuditRepository
    from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor

    try:
        settings = get_settings()
        executor = PostgresSandboxExecutor(settings)
    except Exception as exc:
        _fail(f"evaluation config failed: {type(exc).__name__}", 2)
    try:
        return run_fake_dataset(
            cases,
            dataset=str(dataset),
            settings=settings,
            executor=executor,
            repository=DjangoAuditRepository(),
        )
    except Exception as exc:
        _fail(f"evaluation failed: {type(exc).__name__}", 1)
    finally:
        executor.close()


def _run_openai_eval(dataset: Path) -> EvalReport:
    cases = _load_dataset(dataset, strict=False)
    _ensure_django()
    from pg_optima.composition import ConfigError, orchestrator_scope

    try:
        with orchestrator_scope() as orchestrator:
            return evaluate_cases(
                cases,
                lambda case: orchestrator.run(case.sql),
                dataset=str(dataset),
                provider="openai",
            )
    except ConfigError as exc:
        _fail(str(exc), 2)
    except Exception as exc:
        _fail(f"evaluation failed: {type(exc).__name__}", 1)


@app.callback()
def main() -> None:
    """pg-optima CLI."""


@app.command()
def version() -> None:
    """Print the CLI version."""
    typer.echo("pg-optima 0.1.0")


@app.command()
def audit(
    sql: Annotated[str, typer.Option("--sql", help="SQL statement to audit")],
    max_iterations: Annotated[int | None, typer.Option("--max-iterations", min=1, max=5)] = None,
    allow_indexes: Annotated[bool, typer.Option("--allow-indexes/--no-allow-indexes")] = True,
    max_cost_usd: Annotated[Decimal | None, typer.Option("--max-cost-usd")] = None,
) -> None:
    """Run the audit graph for one SQL statement and print the run as JSON."""
    _ensure_django()
    from pg_optima.composition import ConfigError, orchestrator_scope
    from pg_optima.features.audit_sql.schemas import AuditRunOut

    try:
        with orchestrator_scope() as orchestrator:
            result = orchestrator.run(
                sql,
                max_iterations=max_iterations,
                allow_index_advisory=allow_indexes,
                max_cost_usd=max_cost_usd,
            )
    except ConfigError as exc:
        _fail(str(exc), 1)
    except Exception as exc:
        _fail(f"audit failed: {type(exc).__name__}", 1)

    payload = AuditRunOut.model_validate(result)
    typer.echo(json.dumps(payload.model_dump(mode="json"), indent=2, ensure_ascii=False))


@app.command()
def inspect_schema(
    tables: Annotated[str, typer.Option("--tables", help="Comma-separated table names")] = "",
) -> None:
    """Introspect sandbox tables and print the schema snapshot as JSON."""
    _ensure_django()
    from pg_optima.composition import build_executor
    from pg_optima.config.env import get_settings

    names = [name.strip() for name in tables.split(",") if name.strip()]
    if not names:
        _fail("--tables requires at least one table name", 1)
    try:
        executor = build_executor(get_settings())
        try:
            snapshot = executor.introspect_tables(names)
        finally:
            executor.close()
    except Exception as exc:
        _fail(f"schema inspection failed: {type(exc).__name__}", 1)
    typer.echo(json.dumps(snapshot.model_dump(mode="json"), indent=2, ensure_ascii=False))


@app.command()
def eval(
    dataset: Annotated[Path, typer.Option("--dataset", help="Path to the JSON dataset")],
    provider: Annotated[
        str, typer.Option("--provider", help="LLM provider: openai or fake")
    ] = "openai",
) -> None:
    """Run every dataset case through the audit graph and print a summary."""
    if provider not in {"openai", "fake"}:
        _fail(f"unknown provider: {provider}", 2)
    report = _run_fake_eval(dataset) if provider == "fake" else _run_openai_eval(dataset)
    typer.echo(json.dumps(_report_payload(report), indent=2, ensure_ascii=False))
    raise typer.Exit(0 if report.passed == report.total else 1)
