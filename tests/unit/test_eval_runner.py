"""Gate 1 RED contract tests for the phase 5 eval runner (unit logic only)."""

import copy
import json
import statistics
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from pg_optima.core.contracts import (
    AuditStatus,
    PlanMetrics,
    RouteDecision,
    SchemaSnapshot,
)
from pg_optima.evals import runner
from pg_optima.features.audit_sql.service import AuditIterationResult, AuditResult
from pg_optima.infra.llm.fake import FakeLLMProvider

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET = REPO_ROOT / "evals" / "dataset" / "benchmark_queries.json"
OPTIMIZABLE = {"rewrite_only", "index_advisory"}
FAKE_KEYS = {"route", "diagnosis", "candidate_sql", "proposed_indexes", "usage"}

BASELINE = PlanMetrics(
    execution_time_ms=100.0,
    planning_time_ms=1.0,
    shared_hit_blocks=1000,
    shared_read_blocks=0,
    temp_read_blocks=0,
    temp_written_blocks=0,
    actual_rows=100,
    has_large_seq_scan=True,
)


def _read_real_dataset() -> object:
    if not DATASET.exists():
        pytest.fail(f"required benchmark dataset is missing: {DATASET}")
    return json.loads(DATASET.read_text(encoding="utf-8"))


def _payload_cases(payload: object) -> list[dict]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("cases", "queries"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
    raise AssertionError("dataset payload must be a list or contain 'cases'/'queries'")


def _write_payload(tmp_path: Path, payload: object) -> Path:
    path = tmp_path / "dataset.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _write_cases(tmp_path: Path, cases: list[dict]) -> Path:
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(cases), encoding="utf-8")
    return path


def _audit_iteration(
    *, equivalence_passed: bool, iteration_number: int = 1
) -> AuditIterationResult:
    return AuditIterationResult(
        iteration_number=iteration_number,
        candidate_sql="SELECT id FROM orders",
        proposed_indexes=[],
        explanation="deterministic candidate",
        equivalence_passed=equivalence_passed,
        performance_passed=True,
        failure_code=None,
        feedback_detail="",
        candidate_metrics=None,
        prompt_tokens=0,
        completion_tokens=0,
        latency_ms=0,
    )


def _audit_result(
    *,
    status: AuditStatus,
    route: RouteDecision | None,
    iterations: list[AuditIterationResult],
    prompt_tokens: int,
    completion_tokens: int,
    cost_usd: Decimal,
    buffer_reduction_pct: float | None,
    time_reduction_pct: float | None,
) -> AuditResult:
    return AuditResult(
        run_id=uuid4(),
        status=status,
        route=route,
        original_sql="SELECT id FROM orders",
        baseline_metrics=None,
        best_candidate_sql="",
        best_proposed_indexes=[],
        best_metrics=None,
        buffer_reduction_pct=buffer_reduction_pct,
        time_reduction_pct=time_reduction_pct,
        total_prompt_tokens=prompt_tokens,
        total_completion_tokens=completion_tokens,
        estimated_cost_usd=cost_usd,
        total_latency_ms=0,
        error_message="",
        iterations=iterations,
    )


def _assert_no_decimal(value: object) -> None:
    assert not isinstance(value, Decimal), f"Decimal leaked: {value!r}"
    if isinstance(value, dict):
        for item in value.values():
            _assert_no_decimal(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _assert_no_decimal(item)


def _drop_one_case(payload: object) -> None:
    _payload_cases(payload).pop()


def _duplicate_id(payload: object) -> None:
    cases = _payload_cases(payload)
    cases[1]["id"] = cases[0]["id"]


def _invalid_category(payload: object) -> None:
    _payload_cases(payload)[0]["category"] = "performance"


def _invalid_expected_status(payload: object) -> None:
    _payload_cases(payload)[0]["expected_status"] = "optimized"


def _missing_fake(payload: object) -> None:
    _payload_cases(payload)[0].pop("fake", None)


def _invalid_fake_route(payload: object) -> None:
    _payload_cases(payload)[0]["fake"]["route"] = "unknown_route"


def _too_many_indexes(payload: object) -> None:
    _payload_cases(payload)[0]["fake"]["proposed_indexes"] = ["idx_a", "idx_b", "idx_c"]


def _negative_tokens(payload: object) -> None:
    _payload_cases(payload)[0]["fake"]["usage"]["prompt_tokens"] = -1


def test_real_dataset_has_exact_inventory() -> None:
    cases = runner.load_cases(DATASET, strict=True)

    assert len(cases) == 18
    categories = [case.category for case in cases]
    assert categories.count("security") == 3
    assert categories.count("trivial") == 3
    assert categories.count("rewrite_only") == 5
    assert categories.count("index_advisory") == 5
    assert categories.count("trap") == 2
    assert len({case.id for case in cases}) == 18
    assert sum(category in OPTIMIZABLE for category in categories) == 10


def test_every_real_case_has_complete_fake_block() -> None:
    cases = runner.load_cases(DATASET, strict=True)

    assert cases, "strict loader returned no cases"
    for case in cases:
        assert case.expected_status is not None, case.id
        assert case.expected_route is not None, case.id
        assert case.fake is not None, case.id
        fake = case.fake
        assert set(fake) == FAKE_KEYS, case.id
        assert fake["route"] in {"rewrite_only", "index_advisory"}, case.id

        diagnosis = fake["diagnosis"]
        assert {"bottlenecks", "root_cause", "recommended_strategy"} <= set(diagnosis)
        assert isinstance(diagnosis["bottlenecks"], list), case.id
        assert 1 <= len(diagnosis["bottlenecks"]) <= 5, case.id
        assert all(isinstance(item, str) and item for item in diagnosis["bottlenecks"])
        assert 15 <= len(diagnosis["root_cause"]) <= 800, case.id
        assert 15 <= len(diagnosis["recommended_strategy"]) <= 800, case.id

        assert isinstance(fake["candidate_sql"], str), case.id
        assert len(fake["candidate_sql"]) >= 10, case.id

        indexes = fake["proposed_indexes"]
        assert isinstance(indexes, list), case.id
        assert 0 <= len(indexes) <= 2, case.id
        assert all(isinstance(item, str) for item in indexes), case.id

        usage = fake["usage"]
        assert {"model", "prompt_tokens", "completion_tokens", "latency_ms", "cost_usd"} <= set(
            usage
        )
        assert isinstance(usage["model"], str) and usage["model"].strip(), case.id
        for name in ("prompt_tokens", "completion_tokens", "latency_ms"):
            value = usage[name]
            assert isinstance(value, int) and not isinstance(value, bool), case.id
            assert value >= 0, case.id
        assert isinstance(usage["cost_usd"], Decimal), case.id
        assert usage["cost_usd"] >= 0, case.id


@pytest.mark.parametrize(
    "mutate",
    [
        _drop_one_case,
        _duplicate_id,
        _invalid_category,
        _invalid_expected_status,
        _missing_fake,
        _invalid_fake_route,
        _too_many_indexes,
        _negative_tokens,
    ],
    ids=[
        "17-cases",
        "duplicate-id",
        "invalid-category",
        "invalid-expected-status",
        "missing-fake",
        "invalid-fake-route",
        "too-many-indexes",
        "negative-tokens",
    ],
)
def test_strict_loader_rejects_invalid_dataset(tmp_path: Path, mutate) -> None:
    payload = copy.deepcopy(_read_real_dataset())
    mutate(payload)
    path = _write_payload(tmp_path, payload)

    with pytest.raises(runner.DatasetError) as excinfo:
        runner.load_cases(path, strict=True)

    assert str(excinfo.value).strip()


def test_build_fake_provider_maps_rewrite_union_case(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PGOPTIMA_LLM_API_KEY", raising=False)
    monkeypatch.setenv("PGOPTIMA_LLM_BASE_URL", "http://127.0.0.1:9/v1")

    cases = runner.load_cases(DATASET, strict=True)
    case = next((item for item in cases if item.id == "rewrite-union"), None)
    assert case is not None, "rewrite-union case is missing"
    assert case.fake is not None
    fake = case.fake

    provider = runner.build_fake_provider(case)
    assert isinstance(provider, FakeLLMProvider)

    schema = SchemaSnapshot(tables=[])
    classification = provider.classify_route(case.sql, schema)
    assert classification.route == RouteDecision.REWRITE_ONLY

    diagnosis = provider.diagnose(case.sql, schema, BASELINE)
    assert diagnosis.bottlenecks == fake["diagnosis"]["bottlenecks"]
    assert diagnosis.root_cause == fake["diagnosis"]["root_cause"]
    assert diagnosis.recommended_strategy == fake["diagnosis"]["recommended_strategy"]

    candidate = provider.synthesize(case.sql, schema, diagnosis, RouteDecision.REWRITE_ONLY)
    assert candidate.candidate_sql == fake["candidate_sql"]
    assert candidate.proposed_indexes == fake["proposed_indexes"]

    usage = provider.last_usage
    assert usage is not None
    assert usage.cost_usd == Decimal("0.000120")
    assert usage.model == fake["usage"]["model"]
    assert usage.prompt_tokens == fake["usage"]["prompt_tokens"]
    assert usage.completion_tokens == fake["usage"]["completion_tokens"]


def test_evaluate_cases_aggregates_metrics(tmp_path: Path) -> None:
    path = _write_cases(
        tmp_path,
        [
            {
                "id": "case-accepted-rewrite",
                "category": "rewrite_only",
                "sql": "SELECT id FROM orders",
                "expected_status": "accepted",
                "expected_route": "rewrite_only",
            },
            {
                "id": "case-partial-index",
                "category": "index_advisory",
                "sql": "SELECT id FROM orders",
                "expected_status": "partial_improvement",
                "expected_route": "index_advisory",
            },
            {
                "id": "case-rejected-security",
                "category": "security",
                "sql": "DELETE FROM orders",
                "expected_status": "rejected",
                "expected_route": "rejected_unsafe",
            },
            {
                "id": "case-trap",
                "category": "trap",
                "sql": "SELECT count(*) FROM orders",
                "expected_status": "no_improvement_found",
                "expected_route": "rewrite_only",
            },
        ],
    )
    cases = runner.load_cases(path, strict=False)
    assert len(cases) == 4

    results = {
        "case-accepted-rewrite": _audit_result(
            status=AuditStatus.ACCEPTED,
            route=RouteDecision.REWRITE_ONLY,
            iterations=[_audit_iteration(equivalence_passed=True)],
            prompt_tokens=100,
            completion_tokens=50,
            cost_usd=Decimal("0.000100"),
            buffer_reduction_pct=40.0,
            time_reduction_pct=60.0,
        ),
        "case-partial-index": _audit_result(
            status=AuditStatus.PARTIAL_IMPROVEMENT,
            route=RouteDecision.INDEX_ADVISORY,
            iterations=[_audit_iteration(equivalence_passed=False)],
            prompt_tokens=80,
            completion_tokens=40,
            cost_usd=Decimal("0.000080"),
            buffer_reduction_pct=20.0,
            time_reduction_pct=None,
        ),
        "case-rejected-security": _audit_result(
            status=AuditStatus.REJECTED,
            route=RouteDecision.REJECTED_UNSAFE,
            iterations=[],
            prompt_tokens=0,
            completion_tokens=0,
            cost_usd=Decimal("0.000000"),
            buffer_reduction_pct=None,
            time_reduction_pct=None,
        ),
        "case-trap": _audit_result(
            status=AuditStatus.NO_IMPROVEMENT_FOUND,
            route=RouteDecision.REWRITE_ONLY,
            iterations=[_audit_iteration(equivalence_passed=False)],
            prompt_tokens=10,
            completion_tokens=5,
            cost_usd=Decimal("0.000020"),
            buffer_reduction_pct=None,
            time_reduction_pct=None,
        ),
    }

    report = runner.evaluate_cases(cases, lambda case: results[case.id])

    assert report.total == 4
    assert report.passed == 4
    assert report.failed == 0
    assert report.route_accuracy == 100.0
    assert report.status_accuracy == 100.0
    assert report.accepted == 1
    assert report.partial_improvement == 1
    assert report.no_improvement_found == 1
    assert report.rejected == 1
    assert report.trivial_pass == 0
    assert report.semantic_equivalence_rate == 50.0
    assert report.optimization_success_rate == 100.0
    assert report.median_buffer_reduction_pct == statistics.median([40.0, 20.0])
    assert report.median_time_reduction_pct == statistics.median([60.0])
    assert report.avg_iterations == 0.75
    assert report.total_prompt_tokens == 190
    assert report.total_completion_tokens == 95
    assert report.total_tokens == 285
    assert report.avg_tokens == 71.25
    assert report.estimated_cost_usd == "0.000200"
    assert report.errors == []

    by_id = {case.id: case for case in report.cases}
    assert set(by_id) == set(results)
    assert by_id["case-accepted-rewrite"].equivalence_verified is True
    assert by_id["case-partial-index"].equivalence_verified is False
    assert all(case.passed is True for case in report.cases)


def test_expectation_mismatch_and_legacy_rule(tmp_path: Path) -> None:
    path = _write_cases(
        tmp_path,
        [
            {
                "id": "mismatch-status",
                "category": "rewrite_only",
                "sql": "SELECT id FROM orders",
                "expected_status": "accepted",
                "expected_route": "rewrite_only",
            },
            {
                "id": "mismatch-route",
                "category": "index_advisory",
                "sql": "SELECT id FROM orders",
                "expected_status": "accepted",
                "expected_route": "index_advisory",
            },
            {"id": "legacy-ok", "sql": "SELECT id FROM orders"},
            {"id": "legacy-failed", "sql": "SELECT id FROM orders"},
        ],
    )
    cases = runner.load_cases(path, strict=False)
    assert len(cases) == 4

    results = {
        "mismatch-status": _audit_result(
            status=AuditStatus.REJECTED,
            route=RouteDecision.REWRITE_ONLY,
            iterations=[],
            prompt_tokens=0,
            completion_tokens=0,
            cost_usd=Decimal("0"),
            buffer_reduction_pct=None,
            time_reduction_pct=None,
        ),
        "mismatch-route": _audit_result(
            status=AuditStatus.ACCEPTED,
            route=RouteDecision.REWRITE_ONLY,
            iterations=[],
            prompt_tokens=0,
            completion_tokens=0,
            cost_usd=Decimal("0"),
            buffer_reduction_pct=None,
            time_reduction_pct=None,
        ),
        "legacy-ok": _audit_result(
            status=AuditStatus.ACCEPTED,
            route=None,
            iterations=[],
            prompt_tokens=0,
            completion_tokens=0,
            cost_usd=Decimal("0"),
            buffer_reduction_pct=None,
            time_reduction_pct=None,
        ),
        "legacy-failed": _audit_result(
            status=AuditStatus.FAILED,
            route=None,
            iterations=[],
            prompt_tokens=0,
            completion_tokens=0,
            cost_usd=Decimal("0"),
            buffer_reduction_pct=None,
            time_reduction_pct=None,
        ),
    }

    report = runner.evaluate_cases(cases, lambda case: results[case.id])

    by_id = {case.id: case for case in report.cases}
    assert by_id["mismatch-status"].passed is False
    assert by_id["mismatch-route"].passed is False
    assert by_id["legacy-ok"].passed is True
    assert by_id["legacy-failed"].passed is False
    assert report.passed == 1
    assert report.failed == 3


def test_report_to_dict_is_json_safe(tmp_path: Path) -> None:
    path = _write_cases(
        tmp_path,
        [
            {
                "id": "accepted-case",
                "category": "rewrite_only",
                "sql": "SELECT id FROM orders",
                "expected_status": "accepted",
                "expected_route": "rewrite_only",
            }
        ],
    )
    cases = runner.load_cases(path, strict=False)
    assert len(cases) == 1

    result = _audit_result(
        status=AuditStatus.ACCEPTED,
        route=RouteDecision.REWRITE_ONLY,
        iterations=[_audit_iteration(equivalence_passed=True)],
        prompt_tokens=10,
        completion_tokens=5,
        cost_usd=Decimal("0.000123"),
        buffer_reduction_pct=12.5,
        time_reduction_pct=None,
    )
    report = runner.evaluate_cases(cases, lambda case: result)

    payload = runner.report_to_dict(report)

    assert payload["total"] == 1
    assert payload["estimated_cost_usd"] == "0.000123"
    assert payload["cases"][0]["id"] == "accepted-case"
    _assert_no_decimal(payload)
    encoded = json.dumps(payload)
    assert isinstance(encoded, str)
    assert "0.000123" in encoded
