"""Pydantic request and response schemas for the audit HTTP API."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from pg_optima.core.contracts import AuditStatus, PlanMetrics, RouteDecision


class AuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sql: str = Field(max_length=10000)
    max_iterations: int | None = Field(None, ge=1, le=5)
    allow_index_advisory: bool = True
    max_cost_usd: Decimal | None = Field(None, gt=0)

    @field_validator("sql")
    @classmethod
    def _strip_sql(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("sql must not be empty")
        if "\x00" in stripped:
            raise ValueError("NUL bytes are not allowed in sql")
        return stripped


class AuditIterationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    iteration_number: int
    candidate_sql: str
    proposed_indexes: list[str]
    explanation: str
    equivalence_passed: bool
    performance_passed: bool
    failure_code: str | None
    feedback_detail: str
    candidate_metrics: PlanMetrics | None
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int


class AuditRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_id: UUID
    status: AuditStatus
    route: RouteDecision | None
    original_sql: str
    baseline_metrics: PlanMetrics | None
    best_candidate_sql: str
    best_proposed_indexes: list[str]
    best_metrics: PlanMetrics | None
    buffer_reduction_pct: float | None
    time_reduction_pct: float | None
    total_prompt_tokens: int
    total_completion_tokens: int
    estimated_cost_usd: Decimal
    total_latency_ms: int
    error_message: str
    iterations: list[AuditIterationOut]


class AuditRunDetailOut(AuditRunOut):
    created_at: datetime


class AuditListItemOut(BaseModel):
    run_id: UUID
    status: AuditStatus
    route: RouteDecision | None
    original_sql: str
    created_at: datetime
    estimated_cost_usd: Decimal


class AuditListOut(BaseModel):
    items: list[AuditListItemOut]
    total: int
    limit: int
    offset: int


class ErrorOut(BaseModel):
    detail: str
