"""Strict contract tests for `pg_optima.core.contracts` (architecture section 4)."""

from collections.abc import Callable

import pytest
from pydantic import BaseModel, ValidationError

from pg_optima.core.contracts import (
    AuditStatus,
    DiagnosticReport,
    EquivalenceResult,
    EvaluationFeedback,
    FailureCode,
    GuardResult,
    OptimizationCandidate,
    PlanMetrics,
    RouteDecision,
    RouterClassification,
    SchemaSnapshot,
    TableSchemaInfo,
)


def make_plan_metrics(**overrides: object) -> PlanMetrics:
    data: dict[str, object] = {
        "execution_time_ms": 1.0,
        "planning_time_ms": 0.5,
        "shared_hit_blocks": 10,
        "shared_read_blocks": 20,
        "temp_read_blocks": 30,
        "temp_written_blocks": 40,
        "actual_rows": 100,
        "has_large_seq_scan": False,
    }
    data.update(overrides)
    return PlanMetrics.model_validate(data)


def make_table_info(**overrides: object) -> TableSchemaInfo:
    data: dict[str, object] = {
        "table_name": "orders",
        "estimated_rows": 200_000,
        "total_size_bytes": 1024,
        "columns": ["id", "status"],
        "indexes": ["orders_pkey"],
        "key_stats": ["status: n_distinct=5"],
    }
    data.update(overrides)
    return TableSchemaInfo.model_validate(data)


MODEL_FACTORIES: list[Callable[[], BaseModel]] = [
    lambda: GuardResult(ok=True),
    make_plan_metrics,
    make_table_info,
    lambda: SchemaSnapshot(tables=[make_table_info()]),
    lambda: RouterClassification(route=RouteDecision.REWRITE_ONLY, rationale="rewrite the query"),
    lambda: DiagnosticReport(
        bottlenecks=["Seq Scan"],
        root_cause="missing selective predicate",
        recommended_strategy="add a sargable predicate",
    ),
    lambda: OptimizationCandidate(
        candidate_sql="SELECT 1 FROM orders",
        proposed_indexes=[],
        explanation="remove the non-sargable filter",
    ),
    lambda: EquivalenceResult(is_equivalent=True),
    lambda: EvaluationFeedback(passed=True, detail="candidate accepted"),
]

MODEL_PAYLOADS: list[tuple[type[BaseModel], dict[str, object]]] = [
    (GuardResult, {"ok": True}),
    (
        PlanMetrics,
        {
            "execution_time_ms": 1.0,
            "planning_time_ms": 0.5,
            "shared_hit_blocks": 10,
            "shared_read_blocks": 20,
            "temp_read_blocks": 30,
            "temp_written_blocks": 40,
            "actual_rows": 100,
            "has_large_seq_scan": False,
        },
    ),
    (
        TableSchemaInfo,
        {
            "table_name": "orders",
            "estimated_rows": 200_000,
            "total_size_bytes": 1024,
            "columns": ["id"],
            "indexes": ["orders_pkey"],
            "key_stats": ["status: n_distinct=5"],
        },
    ),
    (SchemaSnapshot, {"tables": []}),
    (
        RouterClassification,
        {"route": RouteDecision.REWRITE_ONLY, "rationale": "rewrite the query"},
    ),
    (
        DiagnosticReport,
        {
            "bottlenecks": ["Seq Scan"],
            "root_cause": "missing selective predicate",
            "recommended_strategy": "add a sargable predicate",
        },
    ),
    (
        OptimizationCandidate,
        {
            "candidate_sql": "SELECT 1 FROM orders",
            "proposed_indexes": [],
            "explanation": "remove the non-sargable filter",
        },
    ),
    (EquivalenceResult, {"is_equivalent": True}),
    (EvaluationFeedback, {"passed": True, "detail": "candidate accepted"}),
]


def test_guard_result_defaults() -> None:
    result = GuardResult(ok=True)

    assert result.failure_code is None
    assert result.detail == ""
    assert result.tables == []
    assert result.has_top_level_order_by is False
    assert result.has_limit_without_order is False


def test_guard_result_accepts_policy_violation() -> None:
    result = GuardResult(ok=False, failure_code=FailureCode.POLICY_VIOLATION)

    assert result.failure_code is FailureCode.POLICY_VIOLATION


def test_plan_metrics_total_buffer_blocks_is_exact() -> None:
    metrics = make_plan_metrics(
        shared_hit_blocks=10,
        shared_read_blocks=20,
        temp_read_blocks=30,
        temp_written_blocks=40,
    )

    assert metrics.total_buffer_blocks == 100


@pytest.mark.parametrize(
    "field",
    [
        "execution_time_ms",
        "planning_time_ms",
        "shared_hit_blocks",
        "shared_read_blocks",
        "temp_read_blocks",
        "temp_written_blocks",
        "actual_rows",
    ],
)
def test_plan_metrics_rejects_negative_values(field: str) -> None:
    with pytest.raises(ValidationError):
        make_plan_metrics(**{field: -1})


def test_table_schema_info_and_snapshot_valid() -> None:
    table = make_table_info()
    snapshot = SchemaSnapshot(tables=[table])

    assert snapshot.tables == [table]
    assert table.table_name == "orders"
    assert table.columns == ["id", "status"]


@pytest.mark.parametrize("route", ["rewrite_only", "index_advisory"])
def test_router_classification_accepts_operational_routes(route: str) -> None:
    classification = RouterClassification.model_validate(
        {"route": route, "rationale": "valid rationale"}
    )

    assert classification.route == RouteDecision(route)


@pytest.mark.parametrize("route", ["rejected_unsafe", "trivial_pass"])
def test_router_classification_rejects_terminal_routes(route: str) -> None:
    with pytest.raises(ValidationError):
        RouterClassification.model_validate({"route": route, "rationale": "valid rationale"})


@pytest.mark.parametrize("rationale_length", [9, 501])
def test_router_classification_rejects_invalid_rationale_length(
    rationale_length: int,
) -> None:
    with pytest.raises(ValidationError):
        RouterClassification(route=RouteDecision.REWRITE_ONLY, rationale="x" * rationale_length)


@pytest.mark.parametrize("rationale_length", [10, 500])
def test_router_classification_accepts_rationale_boundaries(
    rationale_length: int,
) -> None:
    classification = RouterClassification(
        route=RouteDecision.REWRITE_ONLY, rationale="x" * rationale_length
    )

    assert len(classification.rationale) == rationale_length


def test_diagnostic_report_valid() -> None:
    report = DiagnosticReport(
        bottlenecks=["Seq Scan"],
        root_cause="missing selective predicate",
        recommended_strategy="add a sargable predicate",
    )

    assert report.bottlenecks == ["Seq Scan"]


@pytest.mark.parametrize("bottleneck_count", [0, 6])
def test_diagnostic_report_rejects_invalid_bottleneck_count(
    bottleneck_count: int,
) -> None:
    with pytest.raises(ValidationError):
        DiagnosticReport(
            bottlenecks=["bottleneck"] * bottleneck_count,
            root_cause="missing selective predicate",
            recommended_strategy="add a sargable predicate",
        )


@pytest.mark.parametrize("length", [14, 801])
def test_diagnostic_report_rejects_invalid_root_cause_length(length: int) -> None:
    with pytest.raises(ValidationError):
        DiagnosticReport(
            bottlenecks=["Seq Scan"],
            root_cause="x" * length,
            recommended_strategy="add a sargable predicate",
        )


@pytest.mark.parametrize("length", [14, 801])
def test_diagnostic_report_rejects_invalid_strategy_length(length: int) -> None:
    with pytest.raises(ValidationError):
        DiagnosticReport(
            bottlenecks=["Seq Scan"],
            root_cause="missing selective predicate",
            recommended_strategy="x" * length,
        )


def test_optimization_candidate_valid() -> None:
    candidate = OptimizationCandidate(
        candidate_sql="SELECT 1 FROM orders",
        proposed_indexes=["CREATE INDEX idx ON orders (id)"],
        explanation="remove the non-sargable filter",
    )

    assert candidate.proposed_indexes == ["CREATE INDEX idx ON orders (id)"]


def test_optimization_candidate_rejects_short_sql() -> None:
    with pytest.raises(ValidationError):
        OptimizationCandidate(
            candidate_sql="x" * 9,
            proposed_indexes=[],
            explanation="remove the non-sargable filter",
        )


def test_optimization_candidate_rejects_more_than_two_indexes() -> None:
    with pytest.raises(ValidationError):
        OptimizationCandidate(
            candidate_sql="SELECT 1 FROM orders",
            proposed_indexes=["a", "b", "c"],
            explanation="remove the non-sargable filter",
        )


@pytest.mark.parametrize("length", [14, 1001])
def test_optimization_candidate_rejects_invalid_explanation_length(length: int) -> None:
    with pytest.raises(ValidationError):
        OptimizationCandidate(
            candidate_sql="SELECT 1 FROM orders",
            proposed_indexes=[],
            explanation="x" * length,
        )


def test_equivalence_result_defaults() -> None:
    result = EquivalenceResult(is_equivalent=True)

    assert result.missing_in_candidate == 0
    assert result.extra_in_candidate == 0
    assert result.order_verified is False
    assert result.warning is None
    assert result.error_detail is None


def test_evaluation_feedback_allows_null_metrics_and_code() -> None:
    feedback = EvaluationFeedback(passed=False, detail="no metrics yet")

    assert feedback.failure_code is None
    assert feedback.candidate_metrics is None
    assert feedback.buffer_reduction_pct is None
    assert feedback.time_reduction_pct is None


def test_evaluation_feedback_with_failure_and_metrics() -> None:
    metrics = make_plan_metrics()
    feedback = EvaluationFeedback(
        passed=False,
        failure_code=FailureCode.INSUFFICIENT_GAIN,
        detail="only 10% buffer reduction",
        candidate_metrics=metrics,
        buffer_reduction_pct=10.0,
        time_reduction_pct=5.0,
    )

    assert feedback.failure_code is FailureCode.INSUFFICIENT_GAIN
    assert feedback.candidate_metrics == metrics


def test_route_decision_has_exactly_four_values() -> None:
    assert {route.value for route in RouteDecision} == {
        "rejected_unsafe",
        "trivial_pass",
        "rewrite_only",
        "index_advisory",
    }


def test_audit_status_includes_unrecoverable_error() -> None:
    assert AuditStatus.UNRECOVERABLE_ERROR.value == "unrecoverable_error"


def test_failure_code_includes_insufficient_gain() -> None:
    assert FailureCode.INSUFFICIENT_GAIN.value == "insufficient_gain"


@pytest.mark.parametrize(
    ("instance", "field"),
    [
        (GuardResult(ok=True), "ok"),
        (make_plan_metrics(), "execution_time_ms"),
        (make_table_info(), "table_name"),
        (SchemaSnapshot(tables=[]), "tables"),
        (
            RouterClassification(route=RouteDecision.REWRITE_ONLY, rationale="rewrite the query"),
            "rationale",
        ),
        (
            DiagnosticReport(
                bottlenecks=["Seq Scan"],
                root_cause="missing selective predicate",
                recommended_strategy="add a sargable predicate",
            ),
            "root_cause",
        ),
        (
            OptimizationCandidate(
                candidate_sql="SELECT 1 FROM orders",
                proposed_indexes=[],
                explanation="remove the non-sargable filter",
            ),
            "candidate_sql",
        ),
        (EquivalenceResult(is_equivalent=True), "is_equivalent"),
        (EvaluationFeedback(passed=True, detail="candidate accepted"), "passed"),
    ],
)
def test_models_are_frozen(instance: BaseModel, field: str) -> None:
    with pytest.raises(ValidationError):
        setattr(instance, field, None)


@pytest.mark.parametrize(("model_cls", "payload"), MODEL_PAYLOADS)
def test_models_forbid_extra_fields(model_cls: type[BaseModel], payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        model_cls.model_validate({**payload, "unexpected_field": "x"})


@pytest.mark.parametrize("factory", MODEL_FACTORIES)
def test_models_use_strict_model_config(factory: Callable[[], BaseModel]) -> None:
    model_cls = type(factory())

    assert model_cls.model_config["frozen"] is True
    assert model_cls.model_config["extra"] == "forbid"


@pytest.mark.parametrize("field", ["execution_time_ms", "planning_time_ms"])
def test_plan_metrics_rejects_negative_execution_and_planning_time(field: str) -> None:
    with pytest.raises(ValidationError):
        make_plan_metrics(**{field: -0.05})


@pytest.mark.parametrize("length", [15, 800])
def test_diagnostic_report_exact_length_boundaries(length: int) -> None:
    report = DiagnosticReport(
        bottlenecks=["Seq Scan"],
        root_cause="x" * length,
        recommended_strategy="y" * length,
    )

    assert len(report.root_cause) == length
    assert len(report.recommended_strategy) == length


def test_optimization_candidate_exact_length_boundaries() -> None:
    candidate = OptimizationCandidate(
        candidate_sql="x" * 10,
        proposed_indexes=["idx_a", "idx_b"],
        explanation="y" * 15,
    )
    long_explanation = OptimizationCandidate(
        candidate_sql="SELECT 1 FROM orders",
        proposed_indexes=["idx_a", "idx_b"],
        explanation="z" * 1000,
    )

    assert len(candidate.candidate_sql) == 10
    assert len(candidate.proposed_indexes) == 2
    assert len(candidate.explanation) == 15
    assert len(long_explanation.explanation) == 1000


@pytest.mark.parametrize("bottleneck_count", [1, 5])
def test_diagnostic_report_bottleneck_count_boundaries(bottleneck_count: int) -> None:
    report = DiagnosticReport(
        bottlenecks=["bottleneck"] * bottleneck_count,
        root_cause="missing selective predicate",
        recommended_strategy="add a sargable predicate",
    )

    assert len(report.bottlenecks) == bottleneck_count
