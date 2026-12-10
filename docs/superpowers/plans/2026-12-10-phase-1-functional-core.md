# Fase 1 — Functional Core puro: Plan de Implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implementar `src/pg_optima/core/` completo y puro: contratos Pydantic, guardas AST con `sqlglot`, analizador de `EXPLAIN` JSON, reglas del evaluador, presupuesto y constructores de prompts. Cobertura unitaria >= 95 % y Gate 2 en verde.

**Architecture:** Functional Core / Imperative Shell. `core/` no importa Django, `psycopg`, `httpx`, `typer` ni ningún adaptador de I/O. Solo `pydantic`, `sqlglot` y stdlib. La shell imperativa (Fase 2/3) consume estas funciones puras.

**Tech Stack:** Python 3.13, uv, pydantic 2.14, sqlglot 30.40, pytest 9.2, ruff 0.17, ty 1.3, prek.

**Fuente de verdad:** `docs/01-spec.md`, `docs/02-architecture.md` (sección 4), `docs/03-implementation-plan.md` (Fase 1), `docs/04-decisions.md`.

**Alcance:**

- Crear `src/pg_optima/core/__init__.py`, `contracts.py`, `sql_guard.py`, `plan_analyzer.py`, `evaluator_rules.py`, `budget.py`, `prompts.py`.
- Crear `tests/unit/test_contracts.py`, `test_sql_guard.py`, `test_plan_analyzer.py`, `test_evaluator_rules.py`, `test_budget.py`, `test_prompts.py`.
- Sin dependencias nuevas.
- Sin tocar configuración, `infra/`, API, CLI, Docker, `pyproject.toml`, `uv.lock` ni `sandbox/`.

---

## Decisiones mínimas congeladas

Estas decisiones hacen deterministas los tests. No se renegocian durante la implementación.

- **D1 — Mediana por métrica.** `median_metrics(runs)` calcula la mediana de cada métrica numérica sobre N corridas. Métricas enteras usan `round(statistics.median(...))`; métricas `float` usan `statistics.median(...)`. `has_large_seq_scan` se agrega con `any()`. `bottleneck_nodes` es la unión estable: primer orden de aparición, sin duplicados.
- **D2 — Baseline cero.** Si el denominador es `0`, el porcentaje de reducción es `0.0` (sin `ZeroDivisionError`). La guardia de empeoramiento usa comparación directa, no porcentaje: `candidate <= baseline * 1.05`.
- **D3 — `bottleneck_nodes`.** Etiquetas exactas y estables:
  - `Seq Scan on <relation>` si `Node Type == "Seq Scan"` y `Actual Rows > 10000`.
  - `Sort` si `Node Type == "Sort"` y `Temp Read Blocks + Temp Written Blocks > 0`.
  - `Nested Loop` si `Node Type == "Nested Loop"` y `Actual Rows * Actual Loops > 10000`.
- **D4 — `IF NOT EXISTS` en índices.** Se rechaza como `POLICY_VIOLATION`. La creación se valida estrictamente; nada de tolerar carreras implícitas.
- **D5 — `RouterClassification.route`.** El campo es `Literal[RouteDecision.REWRITE_ONLY, RouteDecision.INDEX_ADVISORY]`. `REJECTED_UNSAFE` y `TRIVIAL_PASS` fallan validación de contrato.
- **D6 — Mapeo de fallos de `sql_guard`.** SQL vacío, solo comentarios, error de parseo o raíz ausente: `SYNTAX_ERROR`. Multi-sentencia, raíz que no sea `SELECT` ni unión de `SELECT`, DML/DDL/`COPY`/transacción/`SET`, `SELECT INTO`, locks (`FOR UPDATE/SHARE`), función prohibida y CTE data-modifying: `POLICY_VIOLATION`.
- **D7 — Orden y deduplicación de tablas.** Lista deduplicada y ordenada alfabéticamente de forma ascendente; se excluyen todos los alias de CTE (incluidas CTE anidadas). Nombres tal como los devuelve `sqlglot`.
- **D8 — Mejor candidata parcial.** `select_best_candidate` descarta candidatas que empeoran cualquier métrica más de 5 %. Puntúa con `max(buffer_pct / 20.0, time_pct / 25.0)`; desempata por mayor `buffer_pct`, luego mayor `time_pct`, luego orden de entrada.
- **D9 — Feedback acotado.** `prompts.py` incluye como máximo las últimas 3 entradas de feedback y trunca cada `detail` a 1000 caracteres.
- **D10 — Delimitadores de prompt.** El SQL va entre `<sql>` y `</sql>`; el esquema entre `<schema>` y `</schema>`. Sin timestamps, UUIDs ni orden no determinista.

---

## Matriz de casos límite obligatorios

Cada fila debe existir como test nombrado en la fase RED antes de implementar el módulo.

### `sql_guard.validate_input_sql`

| Caso | Entrada | Resultado esperado |
| :--- | :--- | :--- |
| SQL vacío | `""` | `ok=False`, `SYNTAX_ERROR` |
| Solo espacios | `"   \n\t"` | `ok=False`, `SYNTAX_ERROR` |
| Solo comentario | `"-- nada"` | `ok=False`, `SYNTAX_ERROR` |
| Multi-sentencia | `"SELECT 1; SELECT 2"` | `ok=False`, `POLICY_VIOLATION` |
| Raíz no SELECT: DELETE | `"DELETE FROM orders"` | `ok=False`, `POLICY_VIOLATION` |
| Raíz no SELECT: UPDATE | `"UPDATE orders SET status = 'x'"` | `ok=False`, `POLICY_VIOLATION` |
| Raíz no SELECT: INSERT | `"INSERT INTO orders (id) VALUES (1)"` | `ok=False`, `POLICY_VIOLATION` |
| DDL | `"DROP TABLE orders"`, `"ALTER TABLE orders ADD COLUMN x int"` | `ok=False`, `POLICY_VIOLATION` |
| COPY | `"COPY orders TO STDOUT"` | `ok=False`, `POLICY_VIOLATION` |
| Transacción | `"BEGIN"`, `"COMMIT"` | `ok=False`, `POLICY_VIOLATION` |
| SET | `"SET work_mem = '1MB'"` | `ok=False`, `POLICY_VIOLATION` |
| SELECT INTO | `"SELECT * INTO backup_orders FROM orders"` | `ok=False`, `POLICY_VIOLATION` |
| FOR UPDATE | `"SELECT * FROM orders FOR UPDATE"` | `ok=False`, `POLICY_VIOLATION` |
| FOR SHARE | `"SELECT * FROM orders FOR SHARE"` | `ok=False`, `POLICY_VIOLATION` |
| Función prohibida | `pg_sleep`, `pg_read_file`, `pg_terminate_backend`, `dblink`, `lo_import`, `lo_export` | `ok=False`, `POLICY_VIOLATION` |
| Función schema-qualified | `"SELECT pg_catalog.pg_read_file('/etc/passwd')"` | `ok=False`, `POLICY_VIOLATION` |
| Detección vía `exp.Anonymous` | `"SELECT * FROM dblink('x', 'y') AS t(a int)"` | `ok=False`, `POLICY_VIOLATION` |
| CTE data-modifying | `"WITH d AS (DELETE FROM orders RETURNING *) SELECT * FROM d"` | `ok=False`, `POLICY_VIOLATION` |
| SELECT válido | `"SELECT o.id FROM orders o JOIN customers c ON c.id = o.customer_id"` | `ok=True`, `tables == ["customers", "orders"]` |
| Dedup de tablas | `"SELECT * FROM orders o JOIN orders o2 ON o.id = o2.id"` | `tables == ["orders"]` |
| CTE excluida | `"WITH recent AS (SELECT * FROM orders) SELECT * FROM recent JOIN customers c ON true"` | `tables == ["customers", "orders"]`, sin `"recent"` |
| ORDER BY + LIMIT en SELECT | `"SELECT id FROM orders ORDER BY id LIMIT 10"` | `has_top_level_order_by=True`, `has_limit_without_order=False` |
| ORDER BY + LIMIT en UNION | `"SELECT id FROM orders UNION SELECT id FROM customers ORDER BY id LIMIT 10"` | ambos flags `True`/`False` como el caso SELECT |
| LIMIT sin ORDER BY | `"SELECT id FROM orders LIMIT 10"` | `has_top_level_order_by=False`, `has_limit_without_order=True` |
| ORDER BY solo anidado | `"SELECT * FROM (SELECT id FROM orders ORDER BY id) t"` | ambos flags `False` |
| LIMIT raíz con ORDER BY anidado | `"SELECT * FROM (SELECT id FROM orders ORDER BY id) t LIMIT 5"` | `has_limit_without_order=True` |
| Error de sintaxis | `"SELECT FROM WHERE"` | `ok=False`, `SYNTAX_ERROR` |

### `sql_guard.validate_proposed_indexes`

| Caso | Entrada | Resultado esperado |
| :--- | :--- | :--- |
| Sin índices | `[]`, ruta `REWRITE_ONLY` | `ok=True` |
| Ruta no INDEX_ADVISORY | 1 índice válido, ruta `REWRITE_ONLY` | `ok=False`, `POLICY_VIOLATION` |
| Más de 2 índices | 3 índices, ruta `INDEX_ADVISORY` | `ok=False`, `POLICY_VIOLATION` |
| CREATE INDEX válido | `CREATE INDEX idx_orders_status ON orders (status)` | `ok=True` |
| CREATE UNIQUE INDEX válido | `CREATE UNIQUE INDEX idx_customers_email ON customers (email)` | `ok=True` |
| Índice parcial | `CREATE INDEX idx_orders_paid ON orders (status) WHERE status = 'paid'` | `ok=True` |
| CONCURRENTLY | `CREATE INDEX CONCURRENTLY idx ON orders (status)` | `ok=False`, `POLICY_VIOLATION` |
| Tabla no permitida | `CREATE INDEX idx ON secret_table (id)` con `allowed_tables={"orders"}` | `ok=False`, `POLICY_VIOLATION` |
| IF NOT EXISTS | `CREATE INDEX IF NOT EXISTS idx ON orders (status)` | `ok=False`, `POLICY_VIOLATION` (D4) |
| No es CREATE INDEX | `DROP INDEX idx` | `ok=False`, `POLICY_VIOLATION` |
| Índice por expresión | `CREATE INDEX idx ON orders (lower(status))` | `ok=False`, `POLICY_VIOLATION` |
| Sintaxis inválida | `CREATE INDEX` | `ok=False`, `SYNTAX_ERROR` |

### `plan_analyzer`

| Caso | Entrada | Resultado esperado |
| :--- | :--- | :--- |
| Lista | `list` de una entrada `EXPLAIN` | métricas extraídas |
| Dict | `payload[0]` (entrada individual) | idénticas al caso lista |
| JSON string | `json.dumps(payload)` | idénticas al caso lista |
| Campos ausentes | `[{"Plan": {"Node Type": "Result"}}]` | tiempos/buffers `0`, flags `False`, nodos `[]` |
| Seq Scan 10001 | `Actual Rows = 10001` | `has_large_seq_scan=True`, nodo `Seq Scan on orders` |
| Seq Scan 10000 | `Actual Rows = 10000` | `has_large_seq_scan=False` (estricto `>`) |
| Buffers (nodo raíz) | hit/read/temp del nodo raíz | suma exacta en `total_buffer_blocks` |
| Trivial: 50 buffers | tiempo `5.0`, buffers `50`, sin Seq Scan grande | `is_trivial_plan=True` |
| Trivial: 51 buffers | buffers `51` | `is_trivial_plan=False` |
| Trivial: tiempo 5.0 | tiempo `5.0` | `is_trivial_plan=True` (inclusivo) |
| Trivial: tiempo 5.01 | tiempo `5.01` | `is_trivial_plan=False` |
| Sort con spill | `Temp Read Blocks=4`, `Temp Written Blocks=6` | nodo `Sort` |
| Nested Loop costoso | `Actual Rows=5001`, `Actual Loops=2` | nodo `Nested Loop` |
| Nested Loop límite | `Actual Rows=5000`, `Actual Loops=2` | sin nodo `Nested Loop` |
| Lista vacía / JSON inválido | `[]`, `"{no-json"` | `ValueError` |

### `evaluator_rules`

| Caso | Entrada | Resultado esperado |
| :--- | :--- | :--- |
| Mediana impar robusta | tiempos `[1, 2, 100]` | `2.0` |
| Mediana par | `[1, 2, 3, 10]` | `2.5` |
| Mediana entera par | buffers `[10, 15]` | `round(12.5) == 12` (D1) |
| Booleanos | corridas con `has_large_seq_scan` mixto | `True` si alguna |
| Bottlenecks | `["Sort"]` y `["Seq Scan on orders"]` | `["Sort", "Seq Scan on orders"]` sin duplicados |
| Sin corridas | `[]` | `ValueError` |
| Baseline cero | baseline buffers `0`, tiempo `10`; candidata buffers `1`, tiempo `9` | `buffer_reduction_pct == 0.0`; `INSUFFICIENT_GAIN` |
| Límite buffers 20 % | baseline 100, candidata 80; tiempo candidata `baseline * 1.05` | `passed=True` |
| Límite tiempo 25 % | baseline 100, candidata 75; buffers candidata `baseline * 1.05` | `passed=True` |
| Empeoramiento 5.01 % | buffers −50 %, tiempo `baseline * 1.0501` | `passed=False` |
| Sin mejora | candidata igual a baseline | `passed=False`, `INSUFFICIENT_GAIN` |
| Mejor parcial | candidata B con más reducción normalizada | B seleccionada |
| Sin candidata mejor | todas iguales o peores | `None` |

### `budget`

| Caso | Entrada | Resultado esperado |
| :--- | :--- | :--- |
| Dentro de límites | uso + estimación `==` máximo | `can_afford=True` |
| Tokens excedidos | uso + estimación `>` máximo | `can_afford=False` |
| Coste excedido | `Decimal("0.15")` sobre máximo `Decimal("0.10")` | `can_afford=False` |
| Fail-closed | coste estimado `None`, tokens negativos, coste negativo/NaN | `can_afford=False` |
| Inmutabilidad | `charge(...)` | tracker original sin cambios; nuevo tracker con acumulados |
| Decimal exacto | `0.1 + 0.2` | `Decimal("0.3")` |
| Entrada inválida en charge | negativos o no finitos | `ValueError` |
| Restantes | `remaining_tokens`, `remaining_cost_usd` | diferencias exactas, nunca negativas por saturación |

### `prompts`

| Caso | Entrada | Resultado esperado |
| :--- | :--- | :--- |
| Determinismo | misma entrada dos veces | listas idénticas byte a byte |
| Delimitadores | SQL y esquema | presentes `<sql>...</sql>` y `<schema>...</schema>` |
| Feedback acotado | 5 feedbacks, detalles `fail-1`..`fail-5` | solo `fail-3`, `fail-4`, `fail-5` |
| Truncado de detalle | detalle de 2000 caracteres | máximo 1000 caracteres presentes |
| Sin contradicción REWRITE_ONLY | ruta `REWRITE_ONLY` | prohíbe índices; no dice “at most 2” |
| Sin contradicción INDEX_ADVISORY | ruta `INDEX_ADVISORY` | permite hasta 2; no contiene la prohibición absoluta |
| Ruta inválida | `REJECTED_UNSAFE` o `TRIVIAL_PASS` | `ValueError` |
| Contexto obligatorio | diagnóstico/síntesis | incluye SQL, esquema, baseline o diagnóstico según corresponda |

---

## Orden de ejecución

1. Contratos y tests de contrato (GREEN inmediato).
2. Tests RED de `sql_guard`, `plan_analyzer`, `evaluator_rules`, `budget` y `prompts`. Ningún módulo se implementa antes de que su archivo de test exista y falle.
3. Implementación módulo a módulo con GREEN por módulo.
4. Gate 2 completo.

Regla: cada test nuevo debe ejecutarse y fallar antes de escribir la implementación que lo hace pasar. En los módulos aún inexistentes el primer fallo esperado es `ModuleNotFoundError`; tras crear el módulo, el fallo debe ser de aserción o `NotImplementedError`, nunca un test que pasa en vacío.

---

### Task 1: Contratos Pydantic y tests de contrato

**Files:**

- Create: `src/pg_optima/core/__init__.py`
- Create: `src/pg_optima/core/contracts.py`
- Create: `tests/unit/test_contracts.py`

- [ ] **Step 1: Escribir `tests/unit/test_contracts.py`**

Cubrir, como mínimo:

```python
import pytest
from pydantic import ValidationError

from pg_optima.core.contracts import (
    AuditStatus,
    DiagnosticReport,
    FailureCode,
    GuardResult,
    OptimizationCandidate,
    PlanMetrics,
    RouteDecision,
    RouterClassification,
)


def test_models_are_frozen() -> None:
    result = GuardResult(ok=True)
    with pytest.raises(ValidationError):
        result.ok = False  # type: ignore[misc]


def test_models_forbid_extra_fields() -> None:
    with pytest.raises(ValidationError):
        GuardResult(ok=True, unexpected="x")  # type: ignore[call-arg]
```

Además:

- `test_plan_metrics_total_buffer_blocks`: `10 + 20 + 30 + 40 == 100`.
- `test_plan_metrics_rejects_negative`: cualquier campo `ge=0` negativo lanza `ValidationError`.
- `test_guard_result_defaults`: `tables == []`, `has_top_level_order_by is False`, `has_limit_without_order is False`, `failure_code is None`.
- `test_router_classification_accepts_only_operational_routes`: acepta `"rewrite_only"` y `"index_advisory"`; rechaza `"rejected_unsafe"` y `"trivial_pass"` con `ValidationError` (D5).
- `test_optimization_candidate_rejects_more_than_two_indexes`: 3 índices lanzan `ValidationError`; 2 se aceptan.
- `test_diagnostic_report_requires_bottleneck`: `bottlenecks=[]` lanza `ValidationError`; 6 elementos también.
- `test_enum_values`: `AuditStatus` contiene `UNRECOVERABLE_ERROR`; `FailureCode` contiene `INSUFFICIENT_GAIN`; `RouteDecision` contiene las 4 rutas.
- `test_evaluation_feedback_optional_metrics`: se puede construir con `failure_code=None` y métricas `None`.

- [ ] **Step 2: Verificar RED**

Run: `uv run pytest tests/unit/test_contracts.py -v`

Expected: FAIL con `ModuleNotFoundError: No module named 'pg_optima.core'`.

- [ ] **Step 3: Crear `src/pg_optima/core/__init__.py` vacío y `contracts.py`**

Copiar exactamente los modelos de `docs/02-architecture.md` sección 4. Todos con `ConfigDict(frozen=True, extra="forbid")`. No añadir campos, validadores ni modelos extra.

- [ ] **Step 4: Verificar GREEN**

Run: `uv run pytest tests/unit/test_contracts.py -v`

Expected: todos los tests pasan.

**Done:** `contracts.py` reproduce los 12 modelos/enums del documento; los tests de congelación, `extra="forbid"`, límites de longitud y `Literal` pasan.

---

### Task 2: Tests RED de `sql_guard`

**Files:**

- Create: `tests/unit/test_sql_guard.py`

- [ ] **Step 1: Escribir todos los tests de la matriz de `sql_guard`**

Funciones de test exactas:

- `test_empty_sql_rejected`, `test_whitespace_only_sql_rejected`, `test_comment_only_sql_rejected`
- `test_multiple_statements_rejected`
- `test_non_select_root_rejected` (parametrizado con DELETE, UPDATE, INSERT, DROP, ALTER, COPY, BEGIN, COMMIT, SET, TRUNCATE)
- `test_data_modifying_cte_rejected`
- `test_select_into_rejected`
- `test_row_locks_rejected` (FOR UPDATE, FOR SHARE, FOR NO KEY UPDATE)
- `test_prohibited_functions_rejected` (cada nombre del set + `pg_catalog.pg_read_file` + `dblink` en `FROM`)
- `test_syntax_error_rejected`
- `test_valid_select_ok`
- `test_tables_sorted_and_deduplicated`
- `test_cte_aliases_excluded_from_tables`
- `test_top_level_order_by_and_limit_flags` (SELECT y UNION)
- `test_limit_without_order_flag`
- `test_nested_order_by_is_not_top_level`
- `test_rewrite_only_route_rejects_any_index`
- `test_more_than_two_indexes_rejected`
- `test_valid_create_index_ok`, `test_valid_create_unique_index_ok`, `test_partial_index_ok`
- `test_concurrently_rejected`, `test_if_not_exists_rejected`
- `test_index_on_disallowed_table_rejected`
- `test_non_index_statement_rejected`, `test_expression_index_rejected`
- `test_index_guard_leaves_tables_and_flags_default` (ADR-002)
- `test_index_syntax_error_rejected`

Patrón de aserción:

```python
result = validate_input_sql("DELETE FROM orders")
assert result.ok is False
assert result.failure_code is FailureCode.POLICY_VIOLATION
```

- [ ] **Step 2: Verificar RED**

Run: `uv run pytest tests/unit/test_sql_guard.py -v`

Expected: FAIL con `ModuleNotFoundError: No module named 'pg_optima.core.sql_guard'` o `ImportError` del símbolo.

**Done:** existen tests nombrados para cada fila de la matriz; ninguno pasa todavía.

---

### Task 3: Tests RED de `plan_analyzer`

**Files:**

- Create: `tests/unit/test_plan_analyzer.py`

- [ ] **Step 1: Escribir todos los tests de la matriz de `plan_analyzer`**

Funciones de test exactas:

- `test_analyzes_explain_list`, `test_accepts_single_entry_dict`, `test_accepts_json_string`
- `test_missing_fields_default_to_zero`
- `test_seq_scan_10001_is_large`, `test_seq_scan_10000_is_not_large`
- `test_buffers_are_summed_from_root_node`
- `test_trivial_boundary_buffers_50_accepted`, `test_trivial_boundary_buffers_51_rejected`
- `test_trivial_boundary_time_5_0_accepted`, `test_trivial_boundary_time_5_01_rejected`
- `test_sort_with_temp_spill_is_bottleneck`, `test_sort_without_temp_is_not_bottleneck`
- `test_nested_loop_10001_row_visits_is_bottleneck`, `test_nested_loop_10000_row_visits_is_not_bottleneck`
- `test_bottleneck_nodes_are_stable_and_deduplicated`
- `test_empty_plan_list_raises`, `test_invalid_json_string_raises`
- `test_is_trivial_plan_requires_all_three_conditions`

Los tests deben construir planes realistas anidando hijos en `Plan["Plans"]` y usar `Actual Loops` distinto de 1 para el Nested Loop.

- [ ] **Step 2: Verificar RED**

Run: `uv run pytest tests/unit/test_plan_analyzer.py -v`

Expected: FAIL con `ModuleNotFoundError`.

**Done:** cada caso de la matriz de plan analyzer tiene test; los umbrales usan valores límite exactos.

---

### Task 4: Tests RED de `evaluator_rules`

**Files:**

- Create: `tests/unit/test_evaluator_rules.py`

- [ ] **Step 1: Escribir todos los tests de la matriz de `evaluator_rules`**

Funciones de test exactas:

- `test_median_odd_runs`, `test_median_even_float_runs`, `test_median_even_integer_rounds`
- `test_median_boolean_uses_any`, `test_median_bottlenecks_stable_union`
- `test_median_requires_at_least_one_run`
- `test_zero_baseline_returns_zero_percentage`
- `test_buffer_reduction_20pct_exact_is_accepted`
- `test_time_reduction_25pct_exact_is_accepted`
- `test_buffer_path_accepts_exactly_5pct_time_regression`
- `test_buffer_path_rejects_5_01pct_time_regression`
- `test_time_path_accepts_exactly_5pct_buffer_regression`
- `test_time_path_rejects_5_01pct_buffer_regression`
- `test_no_improvement_returns_insufficient_gain`
- `test_select_best_candidate_prefers_normalized_progress`
- `test_select_best_candidate_returns_none_without_improvement`
- `test_select_best_candidate_tie_keeps_first`

Usar un helper local `make_metrics(...)` que rellene todos los campos de `PlanMetrics` con valores por defecto.

- [ ] **Step 2: Verificar RED**

Run: `uv run pytest tests/unit/test_evaluator_rules.py -v`

Expected: FAIL con `ModuleNotFoundError`.

**Done:** tests de medianas, baseline cero, límites inclusivos y mejor parcial cubiertos; las aserciones de porcentaje usan `pytest.approx` solo donde el float lo exige.

---

### Task 5: Tests RED de `budget`

**Files:**

- Create: `tests/unit/test_budget.py`

- [ ] **Step 1: Escribir todos los tests de la matriz de `budget`**

Funciones de test exactas:

- `test_can_afford_at_exact_limits`
- `test_can_afford_rejects_token_overflow`
- `test_can_afford_rejects_cost_overflow`
- `test_can_afford_fail_closed_on_missing_cost`
- `test_can_afford_fail_closed_on_negative_estimates`
- `test_charge_returns_new_tracker`
- `test_charge_accumulates_decimal_exactly`
- `test_charge_rejects_negative_values`
- `test_charge_rejects_non_finite_decimal`
- `test_remaining_values_are_exact`
- `test_construction_rejects_negative_limits`

- [ ] **Step 2: Verificar RED**

Run: `uv run pytest tests/unit/test_budget.py -v`

Expected: FAIL con `ModuleNotFoundError`.

**Done:** fail-closed cubierto con `None`, negativos y `Decimal("NaN")`; aritmética verificada con `Decimal`, no `float`.

---

### Task 6: Tests RED de `prompts`

**Files:**

- Create: `tests/unit/test_prompts.py`

- [ ] **Step 1: Escribir todos los tests de la matriz de `prompts`**

Funciones de test exactas:

- `test_router_prompt_is_deterministic`
- `test_router_prompt_wraps_sql_and_schema`
- `test_diagnosis_prompt_includes_baseline_metrics`
- `test_synthesis_prompt_includes_diagnosis_and_route`
- `test_synthesis_prompt_rewrite_only_forbids_indexes`
- `test_synthesis_prompt_index_advisory_allows_at_most_two`
- `test_synthesis_prompt_rejects_invalid_route`
- `test_feedback_keeps_only_last_three_entries`
- `test_feedback_detail_is_truncated`
- `test_prompts_have_stable_roles` (`system` primero, `user` después)

- [ ] **Step 2: Verificar RED**

Run: `uv run pytest tests/unit/test_prompts.py -v`

Expected: FAIL con `ModuleNotFoundError`.

**Done:** determinismo comparado con igualdad directa; delimitadores y límites de feedback verificados.

---

### Task 7: Implementar `sql_guard` hasta GREEN

**Files:**

- Create: `src/pg_optima/core/sql_guard.py`
- Test: `tests/unit/test_sql_guard.py`

- [ ] **Step 1: Implementar la API mínima**

```python
PROHIBITED_FUNCTIONS: frozenset[str]

def validate_input_sql(sql: str) -> GuardResult: ...
def validate_proposed_indexes(
    indexes: list[str],
    allowed_tables: set[str],
    route: RouteDecision,
) -> GuardResult: ...
```

Reglas de implementación:

- `sql.strip() == ""` y raíz `None` (solo comentarios) se rechazan antes de parsear como `SYNTAX_ERROR`.
- `sqlglot.parse(sql, read="postgres")`; capturar `sqlglot.errors.ParseError` como `SYNTAX_ERROR`.
- `len(statements) != 1` se rechaza como `POLICY_VIOLATION`.
- Raíz debe ser `exp.Select` o una operación de conjunto (`exp.Union`/set operation) cuyas hojas sean todas `exp.Select`; si la raíz no es `exp.Select` ni una unión de `SELECT`, se rechaza como `POLICY_VIOLATION`. Los flags `ORDER BY`/`LIMIT` se leen del nodo raíz de la unión.
- DML/DDL/`COPY`/transacción/`SET`: rechazo por tipo de raíz y, además, por cualquier nodo DML anidado (CTE data-modifying).
- `exp.Into` en el SELECT se rechaza (SELECT INTO).
- `root.args.get("locks")` no vacío se rechaza (`FOR UPDATE/SHARE`).
- Funciones prohibidas: recorrer `exp.Anonymous`, `exp.Func` y el caso de función en `FROM` (`FROM dblink(...)`); para cada nombre comparar tanto el nombre completo como el último segmento tras `.`, ambos en minúsculas (`pg_catalog.pg_read_file` se compara también como `pg_read_file`), contra `PROHIBITED_FUNCTIONS`.
- Tablas: recorrer `exp.Table`, excluir alias de todos los `exp.CTE` del árbol, deduplicar y ordenar alfabéticamente de forma ascendente (D7).
- Flags: leer `order` y `limit` del nodo raíz (`exp.Select` o la unión completa); `has_limit_without_order = limit and not order`. No leer flags de las hojas de la unión.
- Índices: sin índices devolver `GuardResult(ok=True)`; ruta distinta de `INDEX_ADVISORY` rechaza cualquier índice; máximo 2; cada sentencia debe parsear como exactamente un `exp.Create` con `kind == "INDEX"`.
- Rechazar `concurrently`, `exists` (IF NOT EXISTS, D4), más de una tabla, tabla fuera de `allowed_tables` y cualquier `exp.Func` dentro de la sentencia (índice por expresión).
- Aceptar `UNIQUE`, columnas simples, `INCLUDE` y cláusula parcial `WHERE` con columnas/constantes.
- La validación de índices devuelve `tables` y flags por defecto (ADR-002).

- [ ] **Step 2: Verificar GREEN del módulo**

Run: `uv run pytest tests/unit/test_sql_guard.py -v`

Expected: todos los tests pasan.

**Done:** matriz completa de `sql_guard` en verde, sin mocks y sin I/O.

---

### Task 8: Implementar `plan_analyzer` hasta GREEN

**Files:**

- Create: `src/pg_optima/core/plan_analyzer.py`
- Test: `tests/unit/test_plan_analyzer.py`

- [ ] **Step 1: Implementar la API mínima**

```python
def analyze_plan(plan: str | list[dict] | dict) -> PlanMetrics: ...
def is_trivial_plan(metrics: PlanMetrics) -> bool: ...
```

Reglas de implementación:

- Normalizar entrada: `str` con `json.loads`; `dict` se envuelve en lista salvo que ya sea una entrada con `"Plan"`; lista vacía lanza `ValueError`.
- Recorrer recursivamente el nodo `Plan` y sus `Plans`.
- `execution_time_ms` y `planning_time_ms` desde la primera entrada; ausentes valen `0.0`.
- Sumar `Shared Hit Blocks`, `Shared Read Blocks`, `Temp Read Blocks` y `Temp Written Blocks` del nodo raíz; ausentes valen `0`.
- `actual_rows` es `Actual Rows` del nodo raíz; ausente vale `0`.
- `has_large_seq_scan`: `any(Node Type == "Seq Scan" and Actual Rows > 10000)`.
- `bottleneck_nodes`: aplicar D3 en orden de recorrido, deduplicando etiquetas.
- `is_trivial_plan`: `execution_time_ms <= 5.0 and total_buffer_blocks <= 50 and not has_large_seq_scan`.

- [ ] **Step 2: Verificar GREEN del módulo**

Run: `uv run pytest tests/unit/test_plan_analyzer.py -v`

Expected: todos los tests pasan.

**Done:** las tres formas de entrada producen las mismas métricas; los límites 10000/50/5.0 son inclusivos o estrictos según la spec.

---

### Task 9: Implementar `evaluator_rules` hasta GREEN

**Files:**

- Create: `src/pg_optima/core/evaluator_rules.py`
- Test: `tests/unit/test_evaluator_rules.py`

- [ ] **Step 1: Implementar la API mínima**

```python
def median_metrics(runs: Sequence[PlanMetrics]) -> PlanMetrics: ...
def evaluate_performance(
    baseline: PlanMetrics, candidate: PlanMetrics
) -> EvaluationFeedback: ...
def select_best_candidate(
    baseline: PlanMetrics, candidates: Sequence[PlanMetrics]
) -> PlanMetrics | None: ...
```

Reglas de implementación:

- `median_metrics`: usar `statistics.median`; métricas enteras con `round(...)`; `has_large_seq_scan = any(...)`; unión estable de `bottleneck_nodes` (D1); lista vacía lanza `ValueError`.
- `evaluate_performance`:
  - `buffer_reduction_pct = 0.0` si `baseline.total_buffer_blocks == 0`; si no, `(baseline - candidate) / baseline * 100`.
  - `time_reduction_pct = 0.0` si `baseline.execution_time_ms == 0`; si no, `(baseline - candidate) / baseline * 100`.
  - Aceptar si `(buffer_reduction_pct >= 20.0 and candidate.execution_time_ms <= baseline.execution_time_ms * 1.05)` o `(time_reduction_pct >= 25.0 and candidate.total_buffer_blocks <= baseline.total_buffer_blocks * 1.05)`.
  - Guardias de empeoramiento por comparación directa, nunca por porcentaje (D2).
  - Devolver `EvaluationFeedback` con `candidate_metrics=candidate`, ambos porcentajes y `failure_code=FailureCode.INSUFFICIENT_GAIN` cuando falla.
- `select_best_candidate`: evaluar cada candidata, descartar las que empeoran cualquier métrica más de 5 % o no mejoran ninguna; puntuar con D8; devolver `None` si no queda ninguna.

- [ ] **Step 2: Verificar GREEN del módulo**

Run: `uv run pytest tests/unit/test_evaluator_rules.py -v`

Expected: todos los tests pasan.

**Done:** umbrales inclusivos 20 %/25 %/5 % verificados en sus límites exactos; baseline cero sin excepción; mejor parcial determinista.

---

### Task 10: Implementar `budget` hasta GREEN

**Files:**

- Create: `src/pg_optima/core/budget.py`
- Test: `tests/unit/test_budget.py`

- [ ] **Step 1: Implementar la API mínima**

```python
@dataclass(frozen=True, slots=True)
class BudgetTracker:
    max_tokens: int
    max_cost_usd: Decimal
    used_tokens: int = 0
    used_cost_usd: Decimal = Decimal("0")

    def can_afford(
        self, estimated_tokens: int, estimated_cost_usd: Decimal | None
    ) -> bool: ...
    def charge(
        self, prompt_tokens: int, completion_tokens: int, cost_usd: Decimal
    ) -> "BudgetTracker": ...
    @property
    def remaining_tokens(self) -> int: ...
    @property
    def remaining_cost_usd(self) -> Decimal: ...
```

Reglas de implementación:

- `__post_init__` valida límites y acumulados: no negativos y finitos (`Decimal.is_finite()`); lanza `ValueError`.
- `can_afford` es fail-closed: `estimated_cost_usd is None`, tokens negativos, coste negativo o no finito devuelven `False`. La igualdad exacta con el máximo se acepta (`<=`).
- `charge` valida entradas, no impone el límite (la verificación ocurre antes de la llamada) y devuelve un tracker nuevo con `dataclasses.replace`; el original no muta.
- `remaining_*` usan `max(0, ...)` para no devolver negativos.

- [ ] **Step 2: Verificar GREEN del módulo**

Run: `uv run pytest tests/unit/test_budget.py -v`

Expected: todos los tests pasan.

**Done:** coste siempre `Decimal`; fail-closed y acumulación exacta verificados.

---

### Task 11: Implementar `prompts` hasta GREEN

**Files:**

- Create: `src/pg_optima/core/prompts.py`
- Test: `tests/unit/test_prompts.py`

- [ ] **Step 1: Implementar la API mínima**

```python
MAX_FEEDBACK_ITEMS = 3
MAX_FEEDBACK_DETAIL_CHARS = 1000

def build_router_messages(sql: str, schema: SchemaSnapshot) -> list[dict[str, str]]: ...
def build_diagnosis_messages(
    sql: str, schema: SchemaSnapshot, baseline_metrics: PlanMetrics
) -> list[dict[str, str]]: ...
def build_synthesis_messages(
    sql: str,
    schema: SchemaSnapshot,
    diagnosis: DiagnosticReport,
    route: RouteDecision,
    feedback: Sequence[EvaluationFeedback] = (),
) -> list[dict[str, str]]: ...
```

Reglas de implementación:

- Devolver `[{"role": "system", "content": ...}, {"role": "user", "content": ...}]`.
- Router: instrucción de responder solo `REWRITE_ONLY` o `INDEX_ADVISORY`; SQL entre `<sql>...</sql>` y esquema entre `<schema>...</schema>`.
- Diagnóstico: incluir SQL, esquema y `baseline_metrics.model_dump_json()`; pedir `DiagnosticReport`.
- Síntesis: incluir SQL, esquema, diagnóstico, política de ruta y feedback. Usar `REWRITE_ONLY_POLICY` o `INDEX_ADVISORY_POLICY` según la ruta, nunca ambas.
- Ruta distinta de `REWRITE_ONLY`/`INDEX_ADVISORY` lanza `ValueError`.
- Feedback: últimas 3 entradas (D9); truncar cada `detail` a `MAX_FEEDBACK_DETAIL_CHARS`; formato estable y sin timestamps.
- No usar `random`, `datetime`, `uuid` ni ordenar por hash.

- [ ] **Step 2: Verificar GREEN del módulo**

Run: `uv run pytest tests/unit/test_prompts.py -v`

Expected: todos los tests pasan.

**Done:** prompts deterministas, delimitados y sin instrucciones contradictorias.

---

### Task 12: Gate 2 completo

**Files:** ninguno nuevo.

- [ ] **Step 1: Ejecutar los comandos de Gate 2 en orden**

```bash
uv run pytest tests/unit -v --cov=pg_optima.core --cov-fail-under=95
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run prek run --all-files
uvx bandit -r src
```

Expected:

- Cobertura de `pg_optima.core` >= 95 % (objetivo real: 100 % en líneas y ramas de los seis módulos).
- Suite completa en verde; los tests de integración pueden quedar `skipped` si `sandbox_db` no está levantado.
- `ruff check`, `ruff format --check`, `ty check` y `prek` sin errores.
- `bandit` sin hallazgos (solo se analiza `src`; los tests no entran).

- [ ] **Step 2: Verificar pureza del core**

Run:

```bash
rg -n "^(from|import) (django|psycopg|httpx|typer)" src/pg_optima/core
```

Expected: sin coincidencias.

- [ ] **Step 3: Revisar que no haya cambios fuera de alcance**

Run: `git status --short`

Expected: solo los siete archivos de `src/pg_optima/core/` y los seis archivos de `tests/unit/`. Sin cambios en `pyproject.toml`, `uv.lock`, `docker-compose.yml`, `Dockerfile`, `prek.toml`, `src/pg_optima/config/`, `src/pg_optima/infra/`, `src/pg_optima/cli/` ni `sandbox/`.

**Done:** Gate 2 en verde y alcance respetado. Fase 1 cerrada.

---

## Criterios de aceptación de la fase

1. Los seis módulos de `core/` existen y son puros.
2. Cada fila de la matriz de casos límite tiene al menos un test ejecutable.
3. Cada test falló antes de la implementación correspondiente.
4. `uv run pytest tests/unit --cov=pg_optima.core --cov-fail-under=95` pasa.
5. `uv run ruff check .`, `uv run ruff format --check .`, `uv run ty check`, `uv run prek run --all-files` y `uvx bandit -r src` pasan.
6. No hay dependencias nuevas ni cambios en configuración, infraestructura, API, CLI o Docker.
