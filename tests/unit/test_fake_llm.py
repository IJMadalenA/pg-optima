"""Unit tests for the in-memory FakeLLMProvider (phase 3, T3)."""

from decimal import Decimal

import pytest

from pg_optima.core.contracts import (
    DiagnosticReport,
    EvaluationFeedback,
    FailureCode,
    OptimizationCandidate,
    PlanMetrics,
    RouteDecision,
    RouterClassification,
    SchemaSnapshot,
)
from pg_optima.infra.llm.fake import FakeLLMProvider
from pg_optima.infra.protocols import LLMProviderError, LLMUsage

SQL = "SELECT id FROM orders WHERE status = 'paid'"
SCHEMA = SchemaSnapshot(tables=[])
BASELINE = PlanMetrics(
    execution_time_ms=100.0,
    planning_time_ms=1.0,
    shared_hit_blocks=100,
    shared_read_blocks=0,
    temp_read_blocks=0,
    temp_written_blocks=0,
    actual_rows=10,
    has_large_seq_scan=False,
)


def make_route() -> RouterClassification:
    return RouterClassification(
        route=RouteDecision.REWRITE_ONLY,
        rationale="rewrite the query with a sargable predicate",
    )


def make_diagnosis() -> DiagnosticReport:
    return DiagnosticReport(
        bottlenecks=["Seq Scan"],
        root_cause="the predicate is not sargable for the planner",
        recommended_strategy="rewrite the predicate into a sargable form",
    )


def make_candidate(sql: str = "SELECT id FROM orders WHERE id = 1") -> OptimizationCandidate:
    return OptimizationCandidate(
        candidate_sql=sql,
        proposed_indexes=[],
        explanation="rewrite the predicate so the planner can use it",
    )


def make_usage(**overrides: object) -> LLMUsage:
    data: dict[str, object] = {
        "model": "gpt-4o-mini",
        "prompt_tokens": 40,
        "completion_tokens": 10,
        "latency_ms": 5,
        "cost_usd": Decimal("0.0001"),
    }
    data.update(overrides)
    return LLMUsage(**data)  # type: ignore[arg-type]


def make_fake(**overrides: object) -> FakeLLMProvider:
    data: dict[str, object] = {
        "route": make_route(),
        "diagnosis": make_diagnosis(),
        "candidates": [make_candidate()],
        "usage": make_usage(),
    }
    data.update(overrides)
    return FakeLLMProvider(**data)  # ty: ignore[invalid-argument-type]


def test_calls_record_method_and_synthesize_feedback() -> None:
    fake = make_fake()
    feedback = [
        EvaluationFeedback(
            passed=False,
            failure_code=FailureCode.INSUFFICIENT_GAIN,
            detail="buffer reduction 10.00%",
        )
    ]

    assert fake.classify_route(SQL, SCHEMA) == make_route()
    assert fake.diagnose(SQL, SCHEMA, BASELINE) == make_diagnosis()
    candidate = fake.synthesize(SQL, SCHEMA, make_diagnosis(), RouteDecision.REWRITE_ONLY, feedback)

    assert candidate == make_candidate()
    assert [call.method for call in fake.calls] == ["classify_route", "diagnose", "synthesize"]
    assert list(fake.calls[-1].feedback) == feedback


def test_candidates_are_consumed_in_order_and_last_one_repeats() -> None:
    first = make_candidate("SELECT id FROM orders WHERE id = 1")
    second = make_candidate("SELECT id FROM orders WHERE id = 2")
    fake = make_fake(candidates=[first, second])

    assert fake.synthesize(SQL, SCHEMA, make_diagnosis(), RouteDecision.REWRITE_ONLY) == first
    assert fake.synthesize(SQL, SCHEMA, make_diagnosis(), RouteDecision.REWRITE_ONLY) == second
    assert fake.synthesize(SQL, SCHEMA, make_diagnosis(), RouteDecision.REWRITE_ONLY) == second


def test_empty_candidates_raise_llm_provider_error_on_synthesize() -> None:
    fake = make_fake(candidates=[])

    with pytest.raises(LLMProviderError):
        fake.synthesize(SQL, SCHEMA, make_diagnosis(), RouteDecision.REWRITE_ONLY)


@pytest.mark.parametrize("method", ["classify_route", "diagnose", "synthesize"])
def test_failures_are_raised_per_method(method: str) -> None:
    error = RuntimeError(f"{method} failed")
    fake = make_fake(failures={method: error})

    with pytest.raises(RuntimeError, match=f"{method} failed"):
        if method == "classify_route":
            fake.classify_route(SQL, SCHEMA)
        elif method == "diagnose":
            fake.diagnose(SQL, SCHEMA, BASELINE)
        else:
            fake.synthesize(SQL, SCHEMA, make_diagnosis(), RouteDecision.REWRITE_ONLY)


def test_failure_on_one_method_does_not_block_others() -> None:
    fake = make_fake(failures={"diagnose": RuntimeError("diagnosis backend down")})

    assert fake.classify_route(SQL, SCHEMA) == make_route()
    assert fake.synthesize(SQL, SCHEMA, make_diagnosis(), RouteDecision.REWRITE_ONLY) == (
        make_candidate()
    )


def test_scalar_usage_is_used_for_every_call() -> None:
    usage = make_usage(prompt_tokens=33)
    fake = make_fake(usage=usage)

    assert fake.last_usage is None

    fake.classify_route(SQL, SCHEMA)
    assert fake.last_usage == usage

    fake.diagnose(SQL, SCHEMA, BASELINE)
    assert fake.last_usage == usage

    fake.synthesize(SQL, SCHEMA, make_diagnosis(), RouteDecision.REWRITE_ONLY)
    assert fake.last_usage == usage


def test_usage_sequence_updates_last_usage_and_repeats_last_value() -> None:
    first = make_usage(prompt_tokens=1, completion_tokens=0)
    second = make_usage(prompt_tokens=2, completion_tokens=1)
    fake = make_fake(usage=[first, second])

    fake.classify_route(SQL, SCHEMA)
    assert fake.last_usage == first

    fake.diagnose(SQL, SCHEMA, BASELINE)
    assert fake.last_usage == second

    fake.synthesize(SQL, SCHEMA, make_diagnosis(), RouteDecision.REWRITE_ONLY)
    assert fake.last_usage == second
