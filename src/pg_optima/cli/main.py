import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer

app = typer.Typer(no_args_is_help=True)


def _ensure_django() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pg_optima.config.settings")
    import django

    django.setup()


def _fail(message: str, exit_code: int) -> NoReturn:
    typer.echo(f"error: {message}", err=True)
    raise typer.Exit(exit_code)


def _load_dataset(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        cases = data
    elif isinstance(data, dict):
        cases = data.get("cases", data.get("queries"))
    else:
        raise ValueError("dataset must be a list or an object with 'cases' or 'queries'")
    if not isinstance(cases, list):
        raise ValueError("dataset must contain a list of cases")
    parsed: list[dict[str, Any]] = []
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("each case must be an object")
        sql = case.get("sql")
        if not isinstance(sql, str) or not sql.strip():
            raise ValueError("each case requires a non-empty 'sql' string")
        parsed.append(case)
    return parsed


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
    max_iterations: Annotated[int, typer.Option("--max-iterations", min=1, max=5)] = 3,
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
) -> None:
    """Run every dataset case through the audit graph and print a summary."""
    try:
        cases = _load_dataset(dataset)
    except (OSError, ValueError) as exc:
        _fail(f"invalid dataset: {exc}", 2)

    _ensure_django()
    from pg_optima.composition import ConfigError, orchestrator_scope

    results: list[dict[str, Any]] = []
    try:
        with orchestrator_scope() as orchestrator:
            for index, case in enumerate(cases):
                result = orchestrator.run(case["sql"])
                status = result.status.value
                route = result.route.value if result.route is not None else None
                expected_status = case.get("expected_status")
                expected_route = case.get("expected_route")
                if expected_status is None and expected_route is None:
                    passed = status not in {"failed", "unrecoverable_error"}
                else:
                    passed = (expected_status is None or expected_status == status) and (
                        expected_route is None or expected_route == route
                    )
                results.append(
                    {
                        "id": case.get("id", index),
                        "status": status,
                        "route": route,
                        "passed": passed,
                    }
                )
    except ConfigError as exc:
        _fail(str(exc), 2)
    except Exception as exc:
        _fail(f"evaluation failed: {type(exc).__name__}", 1)

    passed_count = sum(1 for result in results if result["passed"])
    summary = {
        "dataset": str(dataset),
        "total": len(results),
        "passed": passed_count,
        "failed": len(results) - passed_count,
        "cases": results,
    }
    typer.echo(json.dumps(summary, indent=2, ensure_ascii=False))
    raise typer.Exit(0 if passed_count == len(results) else 1)
