"""Unit tests for `pg_optima.core.evaluator_rules` (phase 1, Task 4)."""

import pytest

from pg_optima.core.contracts import EvaluationFeedback, FailureCode, PlanMetrics
from pg_optima.core.evaluator_rules import (
    evaluate_performance,
    median_metrics,
    select_best_candidate,
)


def make_metrics(**overrides: object) -> PlanMetrics:
    data: dict[str, object] = {
        "execution_time_ms": 100.0,
        "planning_time_ms": 0.0,
        "shared_hit_blocks": 100,
        "shared_read_blocks": 0,
        "temp_read_blocks": 0,
        "temp_written_blocks": 0,
        "actual_rows": 100,
        "has_large_seq_scan": False,
        "bottleneck_nodes": [],
    }
    data.update(overrides)
    return PlanMetrics(**data)  # type: ignore[arg-type]


def test_median_odd_runs() -> None:
    runs = [
        make_metrics(execution_time_ms=1.0),
        make_metrics(execution_time_ms=2.0),
        make_metrics(execution_time_ms=100.0),
    ]

    median = median_metrics(runs)

    assert median.execution_time_ms == 2.0


def test_median_even_float_runs() -> None:
    runs = [
        make_metrics(execution_time_ms=1.0),
        make_metrics(execution_time_ms=2.0),
        make_metrics(execution_time_ms=3.0),
        make_metrics(execution_time_ms=10.0),
    ]

    median = median_metrics(runs)

    assert median.execution_time_ms == 2.5


def test_median_even_integer_rounds() -> None:
    runs = [
        make_metrics(shared_hit_blocks=10),
        make_metrics(shared_hit_blocks=15),
    ]

    median = median_metrics(runs)

    assert median.shared_hit_blocks == 12


def test_median_boolean_uses_any() -> None:
    runs = [
        make_metrics(has_large_seq_scan=False),
        make_metrics(has_large_seq_scan=True),
        make_metrics(has_large_seq_scan=False),
    ]

    median = median_metrics(runs)

    assert median.has_large_seq_scan is True


def test_median_bottlenecks_stable_union() -> None:
    runs = [
        make_metrics(bottleneck_nodes=["Sort"]),
        make_metrics(bottleneck_nodes=["Seq Scan on orders", "Sort"]),
    ]

    median = median_metrics(runs)

    assert median.bottleneck_nodes == ["Sort", "Seq Scan on orders"]


def test_median_requires_at_least_one_run() -> None:
    with pytest.raises(ValueError):
        median_metrics([])


def test_zero_baseline_returns_zero_percentage() -> None:
    baseline = make_metrics(
        execution_time_ms=10.0,
        shared_hit_blocks=0,
        shared_read_blocks=0,
        temp_read_blocks=0,
        temp_written_blocks=0,
    )
    candidate = make_metrics(
        execution_time_ms=9.0,
        shared_hit_blocks=1,
        shared_read_blocks=0,
        temp_read_blocks=0,
        temp_written_blocks=0,
    )

    feedback = evaluate_performance(baseline, candidate)

    assert feedback.passed is False
    assert feedback.failure_code is FailureCode.INSUFFICIENT_GAIN
    assert feedback.buffer_reduction_pct == 0.0
    assert feedback.candidate_metrics == candidate


def test_buffer_reduction_20pct_exact_is_accepted() -> None:
    baseline = make_metrics(shared_hit_blocks=100, execution_time_ms=100.0)
    candidate = make_metrics(shared_hit_blocks=80, execution_time_ms=105.0)

    feedback = evaluate_performance(baseline, candidate)

    assert feedback.passed is True
    assert feedback.failure_code is None
    assert feedback.buffer_reduction_pct == pytest.approx(20.0)
    assert feedback.time_reduction_pct == pytest.approx(-5.0)


def test_time_reduction_25pct_exact_is_accepted() -> None:
    baseline = make_metrics(shared_hit_blocks=100, execution_time_ms=100.0)
    candidate = make_metrics(shared_hit_blocks=105, execution_time_ms=75.0)

    feedback = evaluate_performance(baseline, candidate)

    assert feedback.passed is True
    assert feedback.time_reduction_pct == pytest.approx(25.0)
    assert feedback.buffer_reduction_pct == pytest.approx(-5.0)


def test_buffer_path_accepts_exactly_5pct_time_regression() -> None:
    baseline = make_metrics(shared_hit_blocks=100, execution_time_ms=100.0)
    candidate = make_metrics(shared_hit_blocks=80, execution_time_ms=105.0)

    feedback = evaluate_performance(baseline, candidate)

    assert feedback.passed is True


def test_buffer_path_rejects_5_01pct_time_regression() -> None:
    baseline = make_metrics(shared_hit_blocks=100, execution_time_ms=100.0)
    candidate = make_metrics(shared_hit_blocks=80, execution_time_ms=105.01)

    feedback = evaluate_performance(baseline, candidate)

    assert feedback.passed is False
    assert feedback.failure_code is FailureCode.INSUFFICIENT_GAIN


def test_time_path_accepts_exactly_5pct_buffer_regression() -> None:
    baseline = make_metrics(shared_hit_blocks=100, execution_time_ms=100.0)
    candidate = make_metrics(shared_hit_blocks=105, execution_time_ms=75.0)

    feedback = evaluate_performance(baseline, candidate)

    assert feedback.passed is True


def test_time_path_rejects_5_01pct_buffer_regression() -> None:
    baseline = make_metrics(shared_hit_blocks=10000, execution_time_ms=100.0)
    candidate = make_metrics(shared_hit_blocks=10501, execution_time_ms=75.0)

    feedback = evaluate_performance(baseline, candidate)

    assert feedback.passed is False
    assert feedback.failure_code is FailureCode.INSUFFICIENT_GAIN


def test_no_improvement_returns_insufficient_gain() -> None:
    baseline = make_metrics()
    candidate = make_metrics()

    feedback = evaluate_performance(baseline, candidate)

    assert isinstance(feedback, EvaluationFeedback)
    assert feedback.passed is False
    assert feedback.failure_code is FailureCode.INSUFFICIENT_GAIN
    assert feedback.buffer_reduction_pct == 0.0
    assert feedback.time_reduction_pct == 0.0


def test_select_best_candidate_prefers_normalized_progress() -> None:
    baseline = make_metrics(shared_hit_blocks=100, execution_time_ms=100.0)
    buffer_candidate = make_metrics(shared_hit_blocks=80, execution_time_ms=100.0)
    time_candidate = make_metrics(shared_hit_blocks=100, execution_time_ms=70.0)

    selected = select_best_candidate(baseline, [buffer_candidate, time_candidate])

    assert selected is time_candidate


def test_select_best_candidate_discards_more_than_5pct_regression() -> None:
    baseline = make_metrics(shared_hit_blocks=100, execution_time_ms=100.0)
    regressing_candidate = make_metrics(shared_hit_blocks=50, execution_time_ms=106.0)
    good_candidate = make_metrics(shared_hit_blocks=80, execution_time_ms=100.0)

    selected = select_best_candidate(baseline, [regressing_candidate, good_candidate])

    assert selected is good_candidate


def test_select_best_candidate_returns_none_without_improvement() -> None:
    baseline = make_metrics(shared_hit_blocks=100, execution_time_ms=100.0)
    equal = make_metrics(shared_hit_blocks=100, execution_time_ms=100.0)
    worse = make_metrics(shared_hit_blocks=200, execution_time_ms=200.0)

    selected = select_best_candidate(baseline, [equal, worse])

    assert selected is None


def test_select_best_candidate_tie_keeps_first() -> None:
    baseline = make_metrics(shared_hit_blocks=100, execution_time_ms=100.0)
    first = make_metrics(shared_hit_blocks=80, execution_time_ms=100.0)
    second = make_metrics(shared_hit_blocks=80, execution_time_ms=100.0)

    selected = select_best_candidate(baseline, [first, second])

    assert selected is first


def test_buffer_gain_just_below_20pct_is_rejected() -> None:
    baseline = make_metrics(shared_hit_blocks=1000, execution_time_ms=100.0)
    candidate = make_metrics(shared_hit_blocks=801, execution_time_ms=100.0)

    feedback = evaluate_performance(baseline, candidate)

    assert feedback.passed is False
    assert feedback.failure_code is FailureCode.INSUFFICIENT_GAIN
    assert feedback.buffer_reduction_pct == pytest.approx(19.9)


def test_time_gain_just_below_25pct_is_rejected() -> None:
    baseline = make_metrics(shared_hit_blocks=100, execution_time_ms=100.0)
    candidate = make_metrics(shared_hit_blocks=100, execution_time_ms=75.1)

    feedback = evaluate_performance(baseline, candidate)

    assert feedback.passed is False
    assert feedback.failure_code is FailureCode.INSUFFICIENT_GAIN
    assert feedback.time_reduction_pct == pytest.approx(24.9)


def test_select_best_candidate_discards_buffer_regression_despite_time_gain() -> None:
    baseline = make_metrics(shared_hit_blocks=100, execution_time_ms=100.0)
    candidate = make_metrics(shared_hit_blocks=106, execution_time_ms=50.0)

    selected = select_best_candidate(baseline, [candidate])

    assert selected is None


def test_select_best_candidate_keeps_tiny_positive_gain() -> None:
    baseline = make_metrics(shared_hit_blocks=10000, execution_time_ms=100.0)
    candidate = make_metrics(shared_hit_blocks=9995, execution_time_ms=100.0)

    selected = select_best_candidate(baseline, [candidate])

    assert selected is candidate
