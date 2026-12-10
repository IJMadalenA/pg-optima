import json
from collections.abc import Iterator

from pg_optima.core.contracts import PlanMetrics

_TRIVIAL_TIME_MS = 5.0
_TRIVIAL_BUFFER_BLOCKS = 50
_LARGE_SEQ_SCAN_ROWS = 10_000


def _as_float(value: object) -> float:
    return float(value) if isinstance(value, (int, float)) else 0.0


def _as_int(value: object) -> int:
    return int(value) if isinstance(value, (int, float)) else 0


def _iter_nodes(node: dict) -> Iterator[dict]:
    yield node
    for child in node.get("Plans") or []:
        if isinstance(child, dict):
            yield from _iter_nodes(child)


def _as_entries(plan: str | list[dict] | dict) -> list[dict]:
    if isinstance(plan, str):
        try:
            plan = json.loads(plan)
        except json.JSONDecodeError as exc:
            raise ValueError(str(exc)) from exc
    if isinstance(plan, dict):
        return [plan]
    if isinstance(plan, list):
        return plan
    raise ValueError("plan must be a dict, a list of dicts or a JSON string")


def analyze_plan(plan: str | list[dict] | dict) -> PlanMetrics:
    entries = _as_entries(plan)
    if not entries or not isinstance(entries[0], dict):
        raise ValueError("plan must contain at least one EXPLAIN entry")

    explain_entry = entries[0]
    root = explain_entry.get("Plan", explain_entry)
    if not isinstance(root, dict):
        raise ValueError("the Plan field must be an object")

    bottlenecks: list[str] = []
    has_large_seq_scan = False

    for node in _iter_nodes(root):
        node_type = node.get("Node Type", "")
        actual_rows = _as_int(node.get("Actual Rows"))

        if node_type == "Seq Scan" and actual_rows > _LARGE_SEQ_SCAN_ROWS:
            has_large_seq_scan = True
            bottlenecks.append(f"Seq Scan on {node.get('Relation Name', '')}")
        elif node_type == "Sort":
            temp_blocks = _as_int(node.get("Temp Read Blocks")) + _as_int(
                node.get("Temp Written Blocks")
            )
            if temp_blocks > 0:
                bottlenecks.append("Sort")
        elif node_type == "Nested Loop":
            row_visits = actual_rows * _as_int(node.get("Actual Loops"))
            if row_visits > _LARGE_SEQ_SCAN_ROWS:
                bottlenecks.append("Nested Loop")

    return PlanMetrics(
        execution_time_ms=_as_float(explain_entry.get("Execution Time")),
        planning_time_ms=_as_float(explain_entry.get("Planning Time")),
        shared_hit_blocks=_as_int(root.get("Shared Hit Blocks")),
        shared_read_blocks=_as_int(root.get("Shared Read Blocks")),
        temp_read_blocks=_as_int(root.get("Temp Read Blocks")),
        temp_written_blocks=_as_int(root.get("Temp Written Blocks")),
        actual_rows=_as_int(root.get("Actual Rows")),
        has_large_seq_scan=has_large_seq_scan,
        bottleneck_nodes=list(dict.fromkeys(bottlenecks)),
    )


def is_trivial_plan(metrics: PlanMetrics) -> bool:
    return (
        metrics.execution_time_ms <= _TRIVIAL_TIME_MS
        and metrics.total_buffer_blocks <= _TRIVIAL_BUFFER_BLOCKS
        and not metrics.has_large_seq_scan
    )
