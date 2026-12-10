# Arquitectura del Sistema: `pg-optima`

## 1. Stack tecnológico
- **Lenguaje:** Python 3.13+
- **Gestión de entorno y paquetes:** `uv`
- **Linting, formato y tipado estático:** `ruff` y `ty`
- **Pre-commit hooks:** `prek`
- **Framework API y persistencia de estado:** Django 5.2+ + `django-ninja` (contratos Pydantic v2 nativos)
- **Base de datos de aplicación (`app_db`):** PostgreSQL 17
- **Base de datos objetivo aislada (`sandbox_db`):** PostgreSQL 17 (`psycopg` v3 síncrono/asíncrono con pools dedicados)
- **Parsing SQL determinista:** `sqlglot`
- **Validación de esquemas y contratos:** `pydantic` v2 + `pydantic-settings`
- **Cliente LLM:** `httpx` / SDK oficial detrás de una interfaz `Protocol` (sin frameworks agénticos externos)
- **CLI:** `typer` (reutilizando exactamente los mismos casos de uso del núcleo que la API)
- **Contenedores:** Docker + Docker Compose

---

## 2. Principios arquitectónicos (VSA + FCIS)

El código sigue estrictamente **Vertical Slice Architecture (VSA)** combinado con **Functional Core / Imperative Shell (FCIS)**:

- **Functional Core (`src/pg_optima/core/`):** Funciones puras, inmutables y sin I/O. Incluye:
  - Contratos de dominio Pydantic (`contracts.py`).
  - Análisis AST y compuertas de seguridad SQL con `sqlglot` (`sql_guard.py`).
  - Parser y comparador determinista de árboles `EXPLAIN (FORMAT JSON)` (`plan_analyzer.py`).
  - Reglas de decisión del oráculo (`evaluator_rules.py`): cálculo de medianas, umbrales de mejora y transiciones de la máquina de estados.
  - Control de presupuesto (`budget.py`).
  - Constructores puros de prompts (`prompts.py`).
- **Imperative Shell (`src/pg_optima/infra/` y `src/pg_optima/features/`):**
  - Adaptadores de I/O inyectados mediante `Protocol`: `LLMProvider`, `SandboxExecutor`, `AuditRepository`.
  - Slices verticales independientes por capacidad de negocio (`routing`, `schema_introspection`, `audit_optimization`, `evals`).

Regla de dependencias:
`features/` -> `core/` y puertos (`infra/protocols.py`).
`core/` -> **cero importaciones** de Django, `psycopg`, `httpx` o librerías de I/O.

---

## 3. Estructura de directorios

```text
pg-optima/
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml
├── uv.lock
├── .prek.toml
├── README.md
├── docs/
│   ├── 01-spec.md
│   ├── 02-architecture.md
│   ├── 03-implementation-plan.md
│   └── adr/
│       ├── 001-no-agent-framework.md
│       ├── 002-transactional-index-rollback.md
│       └── 003-bidirectional-except-all-equivalence.md
├── sandbox/
│   ├── init/
│   │   ├── 01-roles.sql            # Crea sandbox_ro y sandbox_ddl (sin superuser)
│   │   ├── 02-schema.sql           # Esquema e-commerce realista (customers, orders, order_items, products, events)
│   │   └── 03-seed.sql             # Generación determinista de >= 200k filas con generate_series
├── evals/
│   ├── dataset/
│   │   └── benchmark_queries.json  # 15+ consultas con antipatrones etiquetados
│   ├── runner.py                   # Ejecutor reproducible de benchmarks
│   └── reports/                    # Salidas JSON/MD ignoradas salvo baseline de referencia
├── src/
│   └── pg_optima/
│       ├── config/                 # Settings Django, URLs, WSGI/ASGI, Pydantic Settings
│       │   ├── settings.py
│       │   ├── urls.py
│       │   └── env.py
│       ├── core/                   # FUNCTIONAL CORE (100% puro, sin I/O)
│       │   ├── contracts.py        # DTOs Pydantic de toda la máquina de estados
│       │   ├── sql_guard.py        # Validación AST con sqlglot, extracción de tablas, validación CREATE INDEX
│       │   ├── plan_analyzer.py    # Extracción de métricas y nodos críticos desde EXPLAIN JSON
│       │   ├── evaluator_rules.py  # Reglas deterministas de aceptación, medianas y feedback
│       │   ├── budget.py           # Control estricto de tokens y coste por modelo
│       │   └── prompts.py          # Construcción determinista de mensajes de sistema y usuario
│       ├── infra/                  # IMPERATIVE SHELL (Adaptadores)
│       │   ├── protocols.py        # Interfaces typing.Protocol (LLMProvider, SandboxExecutor, AuditRepository)
│       │   ├── llm/
│       │   │   ├── openai_compat.py
│       │   │   ├── pricing.py      # Tabla de precios por 1M tokens
│       │   │   └── fake.py         # Proveedor determinista para tests
│       │   ├── postgres/
│       │   │   ├── sandbox.py      # Ejecución EXPLAIN, introspección catálogo y equivalencia con ROLLBACK forzado
│       │   │   └── queries.py      # Consultas SQL parametrizadas de catálogo (pg_class, pg_stats, pg_indexes)
│       │   └── telemetry/
│       │       └── logging.py      # Logging estructurado JSON (structlog o logging JSON estándar)
│       ├── features/               # VERTICAL SLICES
│       │   ├── audit_sql/          # Caso de uso principal (Orquestación Routing + Chaining + Evaluator-Optimizer)
│       │   │   ├── models.py       # Modelos Django ORM (AuditRun, AuditIteration)
│       │   │   ├── migrations/
│       │   │   ├── repository.py   # Implementación DjangoAuditRepository
│       │   │   ├── service.py      # Máquina de estados principal (AuditOrchestrator)
│       │   │   ├── api.py          # Endpoints Django-Ninja (/api/v1/audits)
│       │   │   └── schemas.py      # Request/Response HTTP Django-Ninja
│       │   └── health/
│       │       └── api.py          # /api/v1/health (verifica app_db y sandbox_db)
│       └── cli/
│           └── main.py             # Comandos Typer: audit, eval, inspect-schema
└── tests/
    ├── conftest.py
    ├── unit/                       # Pruebas puras del Functional Core (< 1s)
    │   ├── test_sql_guard.py
    │   ├── test_plan_analyzer.py
    │   ├── test_evaluator_rules.py
    │   └── test_budget.py
    └── integration/                # Pruebas con sandbox_db real + app_db + FakeLLMProvider
        ├── test_sandbox_executor.py
        ├── test_equivalence_oracle.py
        ├── test_orchestrator_loop.py
        └── test_api_audits.py
```

---

## 4. Contratos de datos estrictos (`core/contracts.py`)

Todos los modelos deben usar `ConfigDict(frozen=True, extra="forbid")` para impedir mutaciones accidentales y campos inesperados devueltos por los LLMs.

```python
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RouteDecision(StrEnum):
    REJECTED_UNSAFE = "rejected_unsafe"
    TRIVIAL_PASS = "trivial_pass"
    REWRITE_ONLY = "rewrite_only"
    INDEX_ADVISORY = "index_advisory"


class AuditStatus(StrEnum):
    REJECTED = "rejected"
    TRIVIAL_PASS = "trivial_pass"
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
class GuardResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ok: bool
    failure_code: FailureCode | None = None
    detail: str = ""
    tables: list[str] = Field(default_factory=list)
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


class TableSchemaInfo(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    table_name: str
    estimated_rows: int
    total_size_bytes: int
    columns: list[str]
    indexes: list[str]
    key_stats: list[str]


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
```

---

## 5. Máquina de estados explícita (`AuditOrchestrator`)

La ejecución sigue un grafo acíclico determinista con un único bucle acotado (`Evaluator-Optimizer`):

```text
[INPUT SQL]
     │
     ▼
1. SQL_GUARD (sqlglot puro)
     ├── Inválido / Inseguro ──────────────────────────────► [REJECTED] (0 tokens)
     ▼
2. BASELINE_EXPLAIN (sandbox_db, mediana de 3 corridas + 1 warmup)
     ├── <= 5ms AND <= 50 buffers AND sin SeqScan grande ──► [TRIVIAL_PASS] (0 tokens)
     ▼
3. SCHEMA_INTROSPECTION (sandbox_db catálogo solo tablas del AST)
     ▼
4. LLM_ROUTER (modelo rápido -> REWRITE_ONLY | INDEX_ADVISORY)
     ▼
5. LLM_DIAGNOSIS (SQL + SchemaSnapshot + BaselinePlan -> DiagnosticReport)
     ▼
6. OPTIMIZATION_LOOP (i = 1 .. max_iterations, verificando presupuesto antes de cada llamada)
     │
     ├── 6a. LLM_SYNTHESIS (+ feedback previo si i > 1) -> OptimizationCandidate
     ├── 6b. GATE_AST_POLICY (sqlglot: SELECT único + CREATE INDEX permitido solo en INDEX_ADVISORY)
     ├── 6c. GATE_EQUIVALENCE (sandbox_db: transacción aislada + EXCEPT ALL / orden + ROLLBACK)
     ├── 6d. GATE_PERFORMANCE (sandbox_db: mediana EXPLAIN ANALYZE BUFFERS + ROLLBACK)
     │
     ├── ¿Pasa todas las compuertas y umbral? ── SÍ ───────► [ACCEPTED]
     ├── ¿Presupuesto agotado? ───────────────── SÍ ───────► [BUDGET_EXCEEDED]
     └── ¿i < max_iterations? ────────────────── SÍ ───────► Volver a 6a con EvaluationFeedback
                                                NO ───────► [PARTIAL_IMPROVEMENT | NO_IMPROVEMENT_FOUND]
```

---

## 6. Aislamiento de seguridad en `sandbox_db`

El servicio mantiene **dos pools de conexión distintos** hacia `sandbox_db` y un pool independiente gestionado por Django ORM hacia `app_db`:

1. **Rol `sandbox_ro` (usado en `BASELINE_EXPLAIN`, `SCHEMA_INTROSPECTION` y ruta `REWRITE_ONLY`):**
   - Permisos PostgreSQL: únicamente `CONNECT`, `USAGE ON SCHEMA public`, `SELECT ON ALL TABLES IN SCHEMA public`.
   - Toda conexión ejecuta explícitamente `SET TRANSACTION READ ONLY` y `SET LOCAL statement_timeout = '5000ms'`.

2. **Rol `sandbox_ddl` (usado únicamente en ruta `INDEX_ADVISORY`):**
   - Permisos PostgreSQL: solo sobre el esquema de trabajo (`public` de `sandbox_db`), propietario de las tablas de prueba para poder ejecutar `CREATE INDEX`, pero **sin** `SUPERUSER`, **sin** `CREATEDB`, **sin** `CREATEROLE`, **sin** acceso a `pg_read_server_files` ni `pg_execute_server_program`.
   - La ejecución de una candidata con índice se encapsula en un gestor de contexto estricto:
     - `autocommit = False` obligatorio.
     - Ejecuta `CREATE INDEX` validados por AST -> `ANALYZE <tablas>` -> Equivalencia -> `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`.
     - Bloque `finally:` ejecuta **incondicionalmente `conn.rollback()`**.
     - Se añade test de integración explícito verificando que `pg_indexes` en `sandbox_db` permanece inalterado tras ejecutar una ruta `INDEX_ADVISORY`.

---

## 7. Esquema de persistencia en `app_db` (Django ORM)

Dos modelos principales en `features/audit_sql/models.py`:

- **`AuditRun`**
  - `id`: `UUIDField(primary_key=True)`
  - `original_sql`: `TextField`
  - `route`: `CharField` (`RouteDecision`)
  - `status`: `CharField` (`AuditStatus`)
  - `baseline_metrics`: `JSONField(null=True)`
  - `best_candidate_sql`: `TextField(blank=True)`
  - `best_proposed_indexes`: `JSONField(default=list)`
  - `best_metrics`: `JSONField(null=True)`
  - `buffer_reduction_pct`: `FloatField(null=True)`
  - `time_reduction_pct`: `FloatField(null=True)`
  - `total_prompt_tokens`: `IntegerField(default=0)`
  - `total_completion_tokens`: `IntegerField(default=0)`
  - `estimated_cost_usd`: `DecimalField(max_digits=10, decimal_places=6, default=0)`
  - `total_latency_ms`: `IntegerField(default=0)`
  - `error_message`: `TextField(blank=True)`
  - `created_at`: `DateTimeField(auto_now_add=True)`

- **`AuditIteration`**
  - `id`: `UUIDField(primary_key=True)`
  - `run`: `ForeignKey(AuditRun, on_delete=CASCADE, related_name="iterations")`
  - `iteration_number`: `PositiveSmallIntegerField`
  - `candidate_sql`: `TextField`
  - `proposed_indexes`: `JSONField(default=list)`
  - `explanation`: `TextField`
  - `equivalence_passed`: `BooleanField(default=False)`
  - `performance_passed`: `BooleanField(default=False)`
  - `failure_code`: `CharField(blank=True)`
  - `feedback_detail`: `TextField(blank=True)`
  - `candidate_metrics`: `JSONField(null=True)`
  - `prompt_tokens`: `IntegerField(default=0)`
  - `completion_tokens`: `IntegerField(default=0)`
  - `latency_ms`: `IntegerField(default=0)`
  - `created_at`: `DateTimeField(auto_now_add=True)`

---

## 8. Contratos HTTP (Django-Ninja)

| Método | Ruta | Descripción |
| :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Verifica conectividad de `app_db` y `sandbox_db`. |
| `POST` | `/api/v1/audits` | Lanza auditoría SQL (`sql`, `max_iterations`, `allow_index_advisory`, `max_cost_usd`). Devuelve `200` con resumen completo y `run_id`. |
| `GET` | `/api/v1/audits/{run_id}` | Devuelve el detalle completo de `AuditRun` incluyendo todas sus `AuditIteration`. |
| `GET` | `/api/v1/audits` | Lista paginada de auditorías con filtro por `status` y `route`. |