"""Executable entrypoint for the pg-optima benchmark suite."""

from pg_optima.evals.runner import (
    CaseResult,
    DatasetError,
    EvalCase,
    EvalReport,
    build_fake_provider,
    evaluate_cases,
    load_cases,
    report_to_dict,
    run_fake_dataset,
)

__all__ = [
    "CaseResult",
    "DatasetError",
    "EvalCase",
    "EvalReport",
    "build_fake_provider",
    "evaluate_cases",
    "load_cases",
    "report_to_dict",
    "run_fake_dataset",
]

if __name__ == "__main__":
    from pg_optima.cli.main import app

    app()
