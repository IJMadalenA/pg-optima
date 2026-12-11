from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RouteDecision(StrEnum):
    REJECTED_UNSAFE = "rejected_unsafe"
    TRIVIAL_PASS = "trivial_pass"  # nosec B105 - enum state, not a credential
    REWRITE_ONLY = "rewrite_only"
    INDEX_ADVISORY = "index_advisory"


class AuditStatus(StrEnum):
    REJECTED = "rejected"
    TRIVIAL_PASS = "trivial_pass"  # nosec B105 - enum state, not a credential
    ACCEPTED = "accepted"
    PARTIAL_IMPROVEMENT = "partial_improvement"
    NO_IMPROVEMENT_FOUND = "no_improvement_found"
    BUDGET_EXCEEDED = "budget_exceeded"
    FAILED = "failed"
    UNRECOVERABLE_ERROR = "unrecoverable_error"


class FailureCode(StrEnum):
    SYNTAX_ERROR = "syntax_error"
    POLICY_VIOLATION = "policy_violation"
    RUNTIME_ERROR = "runtime_error"
    TIMEOUT = "timeout"
    SCHEMA_MISMATCH = "schema_mismatch"
    SEMANTIC_MISMATCH = "semantic_mismatch"
    INSUFFICIENT_GAIN = "insufficient_gain"


# Contrato único para validar SQL de entrada e índices propuestos. La validación
# de índices deja `tables` y los flags en sus valores por defecto.
class TableRef(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema: str = "public"  # ty: ignore[incompatible-attribute-override]
    name: str


class GuardResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ok: bool
    failure_code: FailureCode | None = None
    detail: str = ""
    tables: list[str] = Field(default_factory=list)
    table_refs: list[TableRef] = Field(default_factory=list)
    has_top_level_order_by: bool = False
    has_limit_without_order: bool = False


class PlanMetrics(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    execution_time_ms: float = Field(ge=0.0)
    planning_time_ms: float = Field(ge=0.0)
    shared_hit_blocks: int = Field(ge=0)
    shared_read_blocks: int = Field(ge=0)
    temp_read_blocks: int = Field(ge=0)
    temp_written_blocks: int = Field(ge=0)
    actual_rows: int = Field(ge=0)
    has_large_seq_scan: bool
    bottleneck_nodes: list[str] = Field(default_factory=list)

    @property
    def total_buffer_blocks(self) -> int:
        return (
            self.shared_hit_blocks
            + self.shared_read_blocks
            + self.temp_read_blocks
            + self.temp_written_blocks
        )


class ColumnSchema(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    data_type: str
    nullable: bool
    default: str | None = None


class ForeignKeySchema(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    columns: list[str]
    referenced_table: str
    referenced_columns: list[str]


class TableSchemaInfo(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    table_name: str
    estimated_rows: int
    total_size_bytes: int
    columns: list[str]
    indexes: list[str]
    key_stats: list[str]
    column_details: list[ColumnSchema] = Field(default_factory=list)
    foreign_keys: list[ForeignKeySchema] = Field(default_factory=list)


class SchemaSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    tables: list[TableSchemaInfo]


class RouterClassification(BaseModel):
    """Salida estructurada del LLM clasificador (Nivel 2)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    route: Literal[RouteDecision.REWRITE_ONLY, RouteDecision.INDEX_ADVISORY]
    rationale: str = Field(min_length=10, max_length=500)


class DiagnosticReport(BaseModel):
    """Salida estructurada del Paso 2 de Prompt Chaining."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bottlenecks: list[str] = Field(min_length=1, max_length=5)
    root_cause: str = Field(min_length=15, max_length=800)
    recommended_strategy: str = Field(min_length=15, max_length=800)


class OptimizationCandidate(BaseModel):
    """Salida estructurada del Paso 3 de Prompt Chaining."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    candidate_sql: str = Field(min_length=10)
    proposed_indexes: list[str] = Field(default_factory=list, max_length=2)
    explanation: str = Field(min_length=15, max_length=1000)


class EquivalenceResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    is_equivalent: bool
    missing_in_candidate: int = 0
    extra_in_candidate: int = 0
    order_verified: bool = False
    warning: str | None = None
    error_detail: str | None = None


class EvaluationFeedback(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    passed: bool
    failure_code: FailureCode | None = None
    detail: str
    candidate_metrics: PlanMetrics | None = None
    buffer_reduction_pct: float | None = None
    time_reduction_pct: float | None = None
