"""Deterministic prompt builders for the prompt-chaining steps."""

from collections.abc import Sequence

from pg_optima.core.contracts import (
    DiagnosticReport,
    EvaluationFeedback,
    PlanMetrics,
    RouteDecision,
    SchemaSnapshot,
)

MAX_FEEDBACK_ITEMS = 3
MAX_FEEDBACK_DETAIL_CHARS = 1000

_ROUTER_SYSTEM = (
    "You are a PostgreSQL query router. Classify the query as rewrite_only or "
    "index_advisory. rewrite_only means the query must be improved without creating "
    "indexes. index_advisory means bounded index advice is allowed. Respond with the "
    "chosen route and a short rationale."
)
_DIAGNOSIS_SYSTEM = (
    "You are a PostgreSQL performance diagnostician. Identify the bottleneck nodes, "
    "the root cause and a recommended strategy. Use only the provided schema and "
    "measured plan metrics. Do not invent statistics."
)
_SYNTHESIS_SYSTEM = (
    "You are a PostgreSQL query optimization engineer. Produce a candidate SQL query "
    "that preserves semantics and improves the measured plan. Explain the change."
)
_REWRITE_ONLY_POLICY = (
    " Do not propose any index, index creation or index modification. Rewrite only the SQL."
)
_INDEX_ADVISORY_POLICY = " You may propose at most 2 indexes when the diagnosis supports them."


def _messages(system: str, user: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _sql_and_schema(sql: str, schema: SchemaSnapshot) -> str:
    return (
        f"<sql>\n{_escape(sql)}\n</sql>\n<schema>\n{_escape(schema.model_dump_json())}\n</schema>"
    )


def build_router_messages(
    sql: str,
    schema: SchemaSnapshot,
) -> list[dict[str, str]]:
    return _messages(_ROUTER_SYSTEM, _sql_and_schema(sql, schema))


def build_diagnosis_messages(
    sql: str,
    schema: SchemaSnapshot,
    baseline_metrics: PlanMetrics,
) -> list[dict[str, str]]:
    user = (
        f"{_sql_and_schema(sql, schema)}\n"
        f"<baseline_metrics>\n{_escape(baseline_metrics.model_dump_json())}\n"
        f"</baseline_metrics>"
    )
    return _messages(_DIAGNOSIS_SYSTEM, user)


def _feedback_block(feedback: Sequence[EvaluationFeedback]) -> str:
    if not feedback:
        return "<feedback>\nNo previous attempts.\n</feedback>"
    lines = ["<feedback>"]
    for item in feedback[-MAX_FEEDBACK_ITEMS:]:
        failure_code = item.failure_code.value if item.failure_code else "none"
        detail = _escape(item.detail[:MAX_FEEDBACK_DETAIL_CHARS])
        lines.append(f"- passed={item.passed} failure_code={failure_code} detail={detail}")
    lines.append("</feedback>")
    return "\n".join(lines)


def build_synthesis_messages(
    sql: str,
    schema: SchemaSnapshot,
    diagnosis: DiagnosticReport,
    route: RouteDecision,
    feedback: Sequence[EvaluationFeedback] = (),
) -> list[dict[str, str]]:
    if route == RouteDecision.REWRITE_ONLY:
        policy = _REWRITE_ONLY_POLICY
    elif route == RouteDecision.INDEX_ADVISORY:
        policy = _INDEX_ADVISORY_POLICY
    else:
        raise ValueError(f"route {route!r} is not valid for synthesis")

    user = (
        f"{_sql_and_schema(sql, schema)}\n"
        f"<diagnosis>\n{_escape(diagnosis.model_dump_json())}\n</diagnosis>\n"
        f"<route>\n{route.value}\n</route>\n"
        f"{_feedback_block(feedback)}"
    )
    return _messages(f"{_SYNTHESIS_SYSTEM}{policy}", user)
