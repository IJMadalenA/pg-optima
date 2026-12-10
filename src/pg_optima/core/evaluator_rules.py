"""Deterministic evaluation rules over measured plan metrics."""

from collections.abc import Sequence
from statistics import median

from pg_optima.core.contracts import EvaluationFeedback, FailureCode, PlanMetrics

_BUFFER_GAIN_THRESHOLD = 20.0
_TIME_GAIN_THRESHOLD = 25.0
_REGRESSION_TOLERANCE = 1.05


def _reduction_pct(baseline: int | float, candidate: int | float) -> float:
    if baseline == 0:
        return 0.0
    return (baseline - candidate) / baseline * 100.0


def median_metrics(runs: Sequence[PlanMetrics]) -> PlanMetrics:
    if not runs:
        raise ValueError("median_metrics requires at least one run")

    return PlanMetrics(
        execution_time_ms=float(median(run.execution_time_ms for run in runs)),
        planning_time_ms=float(median(run.planning_time_ms for run in runs)),
        shared_hit_blocks=round(median(run.shared_hit_blocks for run in runs)),
        shared_read_blocks=round(median(run.shared_read_blocks for run in runs)),
        temp_read_blocks=round(median(run.temp_read_blocks for run in runs)),
        temp_written_blocks=round(median(run.temp_written_blocks for run in runs)),
        actual_rows=round(median(run.actual_rows for run in runs)),
        has_large_seq_scan=any(run.has_large_seq_scan for run in runs),
        bottleneck_nodes=list(dict.fromkeys(node for run in runs for node in run.bottleneck_nodes)),
    )


def evaluate_performance(
    baseline: PlanMetrics,
    candidate: PlanMetrics,
) -> EvaluationFeedback:
    buffer_reduction = _reduction_pct(
        baseline.total_buffer_blocks,
        candidate.total_buffer_blocks,
    )
    time_reduction = _reduction_pct(
        baseline.execution_time_ms,
        candidate.execution_time_ms,
    )
    buffer_path = (
        buffer_reduction >= _BUFFER_GAIN_THRESHOLD
        and candidate.execution_time_ms <= baseline.execution_time_ms * _REGRESSION_TOLERANCE
    )
    time_path = (
        time_reduction >= _TIME_GAIN_THRESHOLD
        and candidate.total_buffer_blocks <= baseline.total_buffer_blocks * _REGRESSION_TOLERANCE
    )
    passed = buffer_path or time_path
    detail = f"buffer reduction {buffer_reduction:.2f}%, time reduction {time_reduction:.2f}%"
    return EvaluationFeedback(
        passed=passed,
        failure_code=None if passed else FailureCode.INSUFFICIENT_GAIN,
        detail=detail,
        candidate_metrics=candidate,
        buffer_reduction_pct=buffer_reduction,
        time_reduction_pct=time_reduction,
    )


def select_best_candidate(
    baseline: PlanMetrics,
    candidates: Sequence[PlanMetrics],
) -> PlanMetrics | None:
    baseline_buffers = baseline.total_buffer_blocks
    baseline_time = baseline.execution_time_ms
    best: PlanMetrics | None = None
    best_key: tuple[float, float, float] | None = None

    for candidate in candidates:
        buffer_pct = _reduction_pct(baseline_buffers, candidate.total_buffer_blocks)
        time_pct = _reduction_pct(baseline_time, candidate.execution_time_ms)
        if candidate.total_buffer_blocks > baseline_buffers:
            continue
        if candidate.execution_time_ms > baseline_time * _REGRESSION_TOLERANCE:
            continue
        if buffer_pct <= 0.0 and time_pct <= 0.0:
            continue

        key = (
            max(buffer_pct / _BUFFER_GAIN_THRESHOLD, time_pct / _TIME_GAIN_THRESHOLD),
            buffer_pct,
            time_pct,
        )
        if best_key is None or key > best_key:
            best = candidate
            best_key = key

    return best
