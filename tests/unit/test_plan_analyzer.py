"""Unit tests for `pg_optima.core.plan_analyzer` (phase 1, Task 3)."""

import json
from typing import Any, cast

import pytest

from pg_optima.core.contracts import PlanMetrics
from pg_optima.core.plan_analyzer import analyze_plan, is_trivial_plan


def plan_node(node_type: str, **fields: object) -> dict[str, object]:
    node: dict[str, object] = {"Node Type": node_type}
    node.update(fields)
    return node


def explain_entry(
    plan: dict[str, object],
    *,
    planning_time: float = 0.0,
    execution_time: float = 0.0,
) -> dict[str, object]:
    return {
        "Plan": plan,
        "Planning Time": planning_time,
        "Execution Time": execution_time,
    }


def sample_explain() -> list[dict[str, object]]:
    inner = plan_node(
        "Seq Scan",
        **{
            "Parent Relationship": "Outer",
            "Parallel Aware": False,
            "Async Capable": False,
            "Relation Name": "orders",
            "Alias": "orders",
            "Startup Cost": 0.0,
            "Total Cost": 1200.0,
            "Plan Rows": 5000,
            "Plan Width": 8,
            "Actual Startup Time": 0.020,
            "Actual Total Time": 2.500,
            "Actual Rows": 12001,
            "Actual Loops": 1,
            "Output": ["id", "customer_id"],
            "Shared Hit Blocks": 100,
            "Shared Read Blocks": 200,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
        },
    )
    root = plan_node(
        "Aggregate",
        **{
            "Strategy": "Hashed",
            "Partial Mode": "Simple",
            "Parallel Aware": False,
            "Async Capable": False,
            "Startup Cost": 1250.0,
            "Total Cost": 1250.5,
            "Plan Rows": 1,
            "Plan Width": 8,
            "Actual Startup Time": 4.100,
            "Actual Total Time": 4.200,
            "Actual Rows": 1,
            "Actual Loops": 1,
            "Output": ["count"],
            "Shared Hit Blocks": 12,
            "Shared Read Blocks": 3,
            "Temp Read Blocks": 1,
            "Temp Written Blocks": 2,
            "Plans": [inner],
        },
    )
    return [explain_entry(root, planning_time=0.321, execution_time=4.567)]


def make_metrics(**overrides: object) -> PlanMetrics:
    data: dict[str, object] = {
        "execution_time_ms": 1.0,
        "planning_time_ms": 0.0,
        "shared_hit_blocks": 0,
        "shared_read_blocks": 0,
        "temp_read_blocks": 0,
        "temp_written_blocks": 0,
        "actual_rows": 0,
        "has_large_seq_scan": False,
        "bottleneck_nodes": [],
    }
    data.update(overrides)
    return PlanMetrics(**data)  # type: ignore[arg-type]


def test_analyzes_explain_list() -> None:
    metrics = analyze_plan(sample_explain())

    assert metrics.execution_time_ms == pytest.approx(4.567)
    assert metrics.planning_time_ms == pytest.approx(0.321)
    assert metrics.actual_rows == 1
    assert metrics.has_large_seq_scan is True
    assert "Seq Scan on orders" in metrics.bottleneck_nodes


def test_accepts_single_entry_dict() -> None:
    expected = analyze_plan(sample_explain())
    metrics = analyze_plan(sample_explain()[0])

    assert metrics == expected


def test_accepts_json_string() -> None:
    expected = analyze_plan(sample_explain())
    metrics = analyze_plan(json.dumps(sample_explain()))

    assert metrics == expected


def test_missing_fields_default_to_zero() -> None:
    metrics = analyze_plan([{"Plan": {"Node Type": "Result"}}])

    assert metrics.execution_time_ms == 0.0
    assert metrics.planning_time_ms == 0.0
    assert metrics.shared_hit_blocks == 0
    assert metrics.shared_read_blocks == 0
    assert metrics.temp_read_blocks == 0
    assert metrics.temp_written_blocks == 0
    assert metrics.total_buffer_blocks == 0
    assert metrics.actual_rows == 0
    assert metrics.has_large_seq_scan is False
    assert metrics.bottleneck_nodes == []


def test_seq_scan_10001_is_large() -> None:
    scan = plan_node(
        "Seq Scan",
        **{"Relation Name": "orders", "Actual Rows": 10001, "Actual Loops": 1},
    )
    metrics = analyze_plan([explain_entry(scan, execution_time=1.0)])

    assert metrics.has_large_seq_scan is True
    assert metrics.bottleneck_nodes == ["Seq Scan on orders"]


def test_seq_scan_10000_is_not_large() -> None:
    scan = plan_node(
        "Seq Scan",
        **{"Relation Name": "orders", "Actual Rows": 10000, "Actual Loops": 1},
    )
    metrics = analyze_plan([explain_entry(scan, execution_time=1.0)])

    assert metrics.has_large_seq_scan is False
    assert metrics.bottleneck_nodes == []


def test_buffers_are_summed_from_root_node() -> None:
    metrics = analyze_plan(sample_explain())

    assert metrics.shared_hit_blocks == 12
    assert metrics.shared_read_blocks == 3
    assert metrics.temp_read_blocks == 1
    assert metrics.temp_written_blocks == 2
    assert metrics.total_buffer_blocks == 18


def test_trivial_boundary_buffers_50_accepted() -> None:
    metrics = make_metrics(execution_time_ms=5.0, shared_hit_blocks=50)

    assert is_trivial_plan(metrics) is True


def test_trivial_boundary_buffers_51_rejected() -> None:
    metrics = make_metrics(execution_time_ms=5.0, shared_hit_blocks=51)

    assert is_trivial_plan(metrics) is False


def test_trivial_boundary_time_5_0_accepted() -> None:
    metrics = make_metrics(execution_time_ms=5.0, shared_hit_blocks=0)

    assert is_trivial_plan(metrics) is True


def test_trivial_boundary_time_5_01_rejected() -> None:
    metrics = make_metrics(execution_time_ms=5.01, shared_hit_blocks=0)

    assert is_trivial_plan(metrics) is False


def test_is_trivial_plan_requires_all_three_conditions() -> None:
    assert is_trivial_plan(make_metrics(execution_time_ms=5.0, shared_hit_blocks=50)) is True
    assert (
        is_trivial_plan(
            make_metrics(
                execution_time_ms=5.0,
                shared_hit_blocks=50,
                has_large_seq_scan=True,
            )
        )
        is False
    )


def test_sort_with_temp_spill_is_bottleneck() -> None:
    sort = plan_node(
        "Sort",
        **{
            "Actual Rows": 10,
            "Actual Loops": 1,
            "Temp Read Blocks": 4,
            "Temp Written Blocks": 6,
        },
    )
    metrics = analyze_plan([explain_entry(sort, execution_time=1.0)])

    assert metrics.bottleneck_nodes == ["Sort"]


def test_sort_without_temp_is_not_bottleneck() -> None:
    sort = plan_node(
        "Sort",
        **{
            "Actual Rows": 10,
            "Actual Loops": 1,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
        },
    )
    metrics = analyze_plan([explain_entry(sort, execution_time=1.0)])

    assert metrics.bottleneck_nodes == []


def test_nested_loop_10001_row_visits_is_bottleneck() -> None:
    nested_loop = plan_node(
        "Nested Loop",
        **{"Actual Rows": 5001, "Actual Loops": 2},
    )
    metrics = analyze_plan([explain_entry(nested_loop, execution_time=1.0)])

    assert metrics.bottleneck_nodes == ["Nested Loop"]


def test_nested_loop_10000_row_visits_is_not_bottleneck() -> None:
    nested_loop = plan_node(
        "Nested Loop",
        **{"Actual Rows": 5000, "Actual Loops": 2},
    )
    metrics = analyze_plan([explain_entry(nested_loop, execution_time=1.0)])

    assert metrics.bottleneck_nodes == []


def test_bottleneck_nodes_are_stable_and_deduplicated() -> None:
    first_scan = plan_node(
        "Seq Scan",
        **{"Relation Name": "orders", "Actual Rows": 20000, "Actual Loops": 1},
    )
    sort = plan_node(
        "Sort",
        **{
            "Actual Rows": 10,
            "Actual Loops": 1,
            "Temp Read Blocks": 1,
            "Temp Written Blocks": 1,
        },
    )
    second_scan = plan_node(
        "Seq Scan",
        **{"Relation Name": "orders", "Actual Rows": 30000, "Actual Loops": 1},
    )
    root = plan_node(
        "Aggregate",
        **{
            "Actual Rows": 1,
            "Actual Loops": 1,
            "Plans": [first_scan, sort, second_scan],
        },
    )

    metrics = analyze_plan([explain_entry(root, execution_time=1.0)])

    assert metrics.bottleneck_nodes == ["Seq Scan on orders", "Sort"]


def test_empty_plan_list_raises() -> None:
    with pytest.raises(ValueError):
        analyze_plan([])


def test_invalid_json_string_raises() -> None:
    with pytest.raises(ValueError):
        analyze_plan("{no-json")


def test_multi_entry_list_uses_first_entry() -> None:
    entries = [
        explain_entry(plan_node("Result"), execution_time=1.0),
        explain_entry(plan_node("Result"), execution_time=99.0),
    ]

    metrics = analyze_plan(entries)

    assert metrics.execution_time_ms == 1.0


def test_rejects_non_mapping_plan() -> None:
    with pytest.raises(ValueError):
        analyze_plan(cast(Any, 42))
    with pytest.raises(ValueError):
        analyze_plan({"Plan": "x"})


def test_ignores_non_list_plans() -> None:
    plan = [{"Plan": {"Node Type": "Result", "Plans": "not-a-list"}}]

    metrics = analyze_plan(plan)

    assert metrics.bottleneck_nodes == []


def test_sort_with_single_temp_block_is_bottleneck() -> None:
    sort = plan_node(
        "Sort",
        **{
            "Actual Rows": 10,
            "Actual Loops": 1,
            "Temp Read Blocks": 1,
            "Temp Written Blocks": 0,
        },
    )

    metrics = analyze_plan([explain_entry(sort, execution_time=1.0)])

    assert metrics.bottleneck_nodes == ["Sort"]


def test_large_non_nested_loop_node_is_not_labeled_nested_loop() -> None:
    sort = plan_node(
        "Sort",
        **{
            "Actual Rows": 20000,
            "Actual Loops": 1,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
        },
    )

    metrics = analyze_plan([explain_entry(sort, execution_time=1.0)])

    assert "Nested Loop" not in metrics.bottleneck_nodes
    assert metrics.bottleneck_nodes == []
