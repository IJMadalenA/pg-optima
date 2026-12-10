# Fase 2 — Sandbox Executor y Oráculo de Equivalencia: Plan de Implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implementar `src/pg_optima/infra/` (protocolos, consultas de catálogo y `PostgresSandboxExecutor`) y dejar verdes los tests de integración reales contra `sandbox_db`, con `ROLLBACK` incondicional en toda transacción de índice y sin acceso a `app_db`.

**Architecture:** Functional Core / Imperative Shell. `core/` ya existe y es puro; Fase 2 añade la shell imperativa de PostgreSQL. `infra/protocols.py` define los contratos `SandboxExecutor`, `LLMProvider` y `AuditRepository`. `infra/postgres/queries.py` contiene solo SQL de catálogo parametrizado. `infra/postgres/sandbox.py` implementa `SandboxExecutor` con dos pools (`sandbox_ro` y `sandbox_ddl`).

**Tech Stack:** Python 3.13, uv, psycopg 3.2 (+ `psycopg_pool`), sqlglot 30.x, PostgreSQL 17, Docker Compose, pytest 9, ruff, ty, prek.

**Fuente de verdad:** `docs/01-spec.md` (compuertas 2–3), `docs/02-architecture.md` (§4–§7), `docs/03-implementation-plan.md` (Fase 2), `docs/04-decisions.md`.

**Rama:** `feat/phase-2-sandbox`, creada desde `main` en `239d649`.

**Alcance:**

- Modificar `sandbox/init/03-seed.sql` y `docker-compose.yml` (marker + healthcheck).
- Crear `src/pg_optima/infra/__init__.py`, `protocols.py`, `postgres/__init__.py`, `postgres/queries.py`, `postgres/sandbox.py`.
- Documentar el wipe de volúmenes en `README.md`.
- Tests de integración en `tests/integration/test_sandbox_executor.py` y `tests/integration/test_equivalence_oracle.py`: **los escribe Gate 1**. El implementador no crea, edita ni debilita tests.

**Fuera de alcance:**

- `infra/llm/`, `features/`, API, CLI, telemetría y `FakeLLMProvider` (Fase 3).
- Cambios en `pyproject.toml`, `uv.lock`, `prek.toml`, `src/pg_optima/core/` o `src/pg_optima/config/`.
- `COMMIT` en transacciones de evaluación, conexión a `app_db`, superuser o DDL persistente.

---

## Decisiones congeladas

No se renegocian durante la implementación.

### A) Marker de seed y healthcheck

Al final de `sandbox/init/03-seed.sql`, **después** de `GRANT SELECT ON ALL TABLES IN SCHEMA public TO sandbox_ro;` y **antes** de `RESET ROLE;`:

```sql
CREATE TABLE seed_complete (
    completed_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO seed_complete DEFAULT VALUES;
REVOKE ALL ON seed_complete FROM PUBLIC, sandbox_ro, sandbox_ddl;
```

El marker se crea después del `GRANT SELECT ON ALL TABLES`, de modo que no hereda `SELECT` para `sandbox_ro`. El `REVOKE` elimina cualquier privilegio por defecto. El healthcheck de `sandbox_db` exige a la vez servidor TCP y marker:

```yaml
healthcheck:
  test:
    [
      "CMD-SHELL",
      "pg_isready -h 127.0.0.1 -U sandbox_admin -d sandbox && PGPASSWORD=sandbox_admin psql -h 127.0.0.1 -U sandbox_admin -d sandbox -tAc 'SELECT 1 FROM seed_complete LIMIT 1' | grep -qx 1",
    ]
  interval: 3s
  timeout: 3s
  retries: 40
  start_period: 120s
```

`pg_isready -h 127.0.0.1` falla durante el servidor temporal de inicialización (escucha solo en socket Unix), y la consulta falla si `seed_complete` no existe o está vacía. `start_period: 120s` y `retries: 40` cubren el seed de 1.15M filas con margen; si una máquina tarda más, se suben ambos valores, nunca se rebajan.

El cambio de healthcheck/seed exige recrear volúmenes:

```bash
docker compose down -v
docker compose up -d --build
```

`down -v` borra `app_db_data` y `sandbox_db_data`. `app_db` se reconstruye con las migraciones Django al arrancar `app`; `sandbox_db` se reconstruye con el seed determinista. El wipe queda documentado en `README.md`.

### B) `src/pg_optima/infra/protocols.py`

Solo estos tres protocolos y las excepciones tipadas. Sin métodos extra.

```python
from collections.abc import Mapping, Sequence
from typing import Protocol
from uuid import UUID

from pg_optima.core.contracts import (
    DiagnosticReport,
    EquivalenceResult,
    EvaluationFeedback,
    FailureCode,
    OptimizationCandidate,
    PlanMetrics,
    RouteDecision,
    RouterClassification,
    SchemaSnapshot,
)


class SandboxExecutor(Protocol):
    def introspect_tables(self, table_names: list[str]) -> SchemaSnapshot: ...

    def measure_explain(
        self, sql: str, proposed_indexes: Sequence[str] = ()
    ) -> PlanMetrics: ...

    def check_equivalence(
        self,
        original_sql: str,
        candidate_sql: str,
        proposed_indexes: Sequence[str],
        preserve_order: bool,
    ) -> EquivalenceResult: ...


class SandboxError(RuntimeError):
    failure_code: FailureCode = FailureCode.RUNTIME_ERROR


class SandboxTimeoutError(SandboxError):
    failure_code = FailureCode.TIMEOUT


class SandboxRuntimeError(SandboxError):
    failure_code = FailureCode.RUNTIME_ERROR


class SandboxSchemaMismatchError(SandboxError):
    failure_code = FailureCode.SCHEMA_MISMATCH


class LLMProvider(Protocol):
    """Implementación real y Fake en Fase 3. Espejo de core/prompts.py."""

    def classify_route(self, sql: str, schema: SchemaSnapshot) -> RouterClassification: ...

    def diagnose(
        self, sql: str, schema: SchemaSnapshot, baseline_metrics: PlanMetrics
    ) -> DiagnosticReport: ...

    def synthesize(
        self,
        sql: str,
        schema: SchemaSnapshot,
        diagnosis: DiagnosticReport,
        route: RouteDecision,
        feedback: Sequence[EvaluationFeedback] = (),
    ) -> OptimizationCandidate: ...


class AuditRepository(Protocol):
    """Tipado fuerte contra modelos Django en Fase 3/4; no se implementa en Fase 2."""

    def save_run(self, run: Mapping[str, object]) -> None: ...

    def save_iteration(self, run_id: UUID, iteration: Mapping[str, object]) -> None: ...

    def get_run(self, run_id: UUID) -> Mapping[str, object] | None: ...
```

Reglas de mensajes de `SandboxError` y subclases: nunca incluir DSN, usuario, contraseña ni `str(exc)` completo. Solo `tipo + SQLSTATE + message_primary`; por ejemplo:

```text
QueryCanceled: SQLSTATE 57014: canceling statement due to statement timeout
```

### C) `src/pg_optima/infra/postgres/queries.py`

Solo SQL de catálogo parametrizado. Se filtran `nspname = 'public'` y `relname/attrelid = ANY(%s)`; **jamás** se interpola un nombre de tabla. Cuatro constantes:

```python
RELATIONS_SQL = """
SELECT c.relname,
       c.reltuples,
       pg_total_relation_size(c.oid) AS total_size_bytes
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relkind IN ('r', 'p')
  AND c.relname = ANY(%s)
ORDER BY c.relname
"""

COLUMNS_SQL = """
SELECT c.relname,
       a.attname,
       format_type(a.atttypid, a.atttypmod) AS format_type,
       a.attnotnull,
       a.attnum
FROM pg_attribute AS a
JOIN pg_class AS c ON c.oid = a.attrelid
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relname = ANY(%s)
  AND a.attnum > 0
  AND NOT a.attisdropped
ORDER BY c.relname, a.attnum
"""

INDEXES_SQL = """
SELECT tablename AS relname,
       indexname,
       indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename = ANY(%s)
ORDER BY tablename, indexname
"""

STATS_SQL = """
SELECT tablename AS relname,
       attname,
       n_distinct,
       null_frac
FROM pg_stats
WHERE schemaname = 'public'
  AND tablename = ANY(%s)
ORDER BY tablename, attname
"""
```

Precondición: el parámetro es siempre `list[str]` con los nombres ya extraídos por `sql_guard`; las consultas no construyen identificadores.

### D) `src/pg_optima/infra/postgres/sandbox.py`

`PostgresSandboxExecutor(settings: Settings)`:

- Dos `psycopg_pool.ConnectionPool` separados: uno con `settings.sandbox_ro_dsn` y otro con `settings.sandbox_ddl_dsn`.
- `close()` idempotente y usable como context manager (`__enter__` devuelve `self`; `__exit__` llama a `close()`).
- Nunca abre conexión a `app_db`, nunca usa superuser y nunca ejecuta `COMMIT` en transacciones de evaluación.

#### `measure_explain(sql, proposed_indexes=())`

Sin índices (pool `ro`):

1. Abrir una transacción con el pool `ro`.
2. Primera sentencia: `SET TRANSACTION READ ONLY`.
3. `set_config('statement_timeout', <str(sandbox_statement_timeout_ms)>, true)`.
4. `set_config('lock_timeout', <str(sandbox_statement_timeout_ms)>, true)`.
5. `set_config('search_path', 'pg_catalog, public', true)`.
6. Ejecutar **1 warmup descartado** y **3 mediciones** de `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) <sql>`.
7. Pasar cada resultado a `core.plan_analyzer.analyze_plan` (acepta `list`, `dict` o `str`).
8. Devolver `core.evaluator_rules.median_metrics(mediciones)`.

`set_config` recibe `text`: pasar el timeout como `str(ms)` (o `%s::text`), nunca como entero sin cast.

Con `proposed_indexes` no vacío (pool `ddl`):

1. Abrir conexión con `autocommit=False`.
2. `set_config('statement_timeout', <str(sandbox_index_timeout_ms)>, true)`.
3. `set_config('lock_timeout', <str(sandbox_index_timeout_ms)>, true)`.
4. `set_config('search_path', 'pg_catalog, public', true)`.
5. Ejecutar los `CREATE INDEX` en orden.
6. Extraer la tabla de cada `CREATE INDEX` con `sqlglot` (`parse_one(..., read="postgres")` + `find(exp.Table)`) y ejecutar `ANALYZE` una vez por tabla afectada, en orden de aparición, usando `psycopg.sql.Identifier` (nunca interpolación).
7. Medir el warmup y las 3 corridas con la **misma conexión**.
8. En `finally`, `conn.rollback()` **incondicional**. El índice no debe existir después.
9. Si falla la creación o la consulta: rollback y excepción traducida.

#### `check_equivalence(original_sql, candidate_sql, proposed_indexes, preserve_order)`

Con `proposed_indexes` vacío se usa una transacción `ro` (`SET TRANSACTION READ ONLY`, timeouts y `search_path` de lectura). Con `proposed_indexes` no vacío, **todo** ocurre en la transacción `ddl`: creación de índices, `ANALYZE`, preflight, guard de filas y comparación; `conn.rollback()` incondicional en `finally`.

Secuencia:

1. Normalizar el SQL quitando el `;` final antes de envolverlo en CTEs.
2. **Preflight de esquema:** ejecutar `SELECT * FROM (<sql>) AS q LIMIT 0` para original y candidata. Comparar `cursor.description`; si el número de columnas difiere, lanzar `SandboxSchemaMismatchError`.
3. **Guard `max_equivalence_rows`:** contar ambas CTEs con un límite de `max_equivalence_rows + 1` por lado:

   ```sql
   WITH orig AS (<original_sql>),
        cand AS (<candidate_sql>)
   SELECT
       (SELECT count(*) FROM (SELECT 1 FROM orig LIMIT %s) AS o) AS original_count,
       (SELECT count(*) FROM (SELECT 1 FROM cand LIMIT %s) AS c) AS candidate_count
   ```

   Si cualquiera supera `settings.max_equivalence_rows`, devolver `EquivalenceResult(is_equivalent=False, warning="MAX_EQUIVALENCE_ROWS_EXCEEDED")` sin comparar (fail-closed). `missing_in_candidate` y `extra_in_candidate` quedan a `0`.
4. **LIMIT sin ORDER BY:** si `sql_guard.validate_input_sql(original_sql).has_limit_without_order` es `True`, devolver `warning="NON_DETERMINISTIC_ORDER"` y verificar **solo esquema + recuento**: `is_equivalent = original_count == candidate_count`; sin comparación posicional ni multiconjunto.
5. **Multiconjunto bidireccional:**

   ```sql
   WITH orig AS (<original_sql>),
        cand AS (<candidate_sql>)
   SELECT 'missing_in_candidate' AS diff_type, count(*) AS cnt
   FROM (SELECT * FROM orig EXCEPT ALL SELECT * FROM cand) AS m
   UNION ALL
   SELECT 'extra_in_candidate', count(*)
   FROM (SELECT * FROM cand EXCEPT ALL SELECT * FROM orig) AS e
   ```

   `is_equivalent = missing == 0 and extra == 0`.
6. **Verificación posicional:** solo si `preserve_order=True`, `has_top_level_order_by=True` y `has_limit_without_order=False`. Usar `ROW_NUMBER() OVER ()` sobre ambas CTEs y doble `EXCEPT ALL`:

   ```sql
   WITH orig AS (<original_sql>),
        cand AS (<candidate_sql>),
        orig_numbered AS (
            SELECT ROW_NUMBER() OVER () AS __pg_optima_rn, * FROM orig
        ),
        cand_numbered AS (
            SELECT ROW_NUMBER() OVER () AS __pg_optima_rn, * FROM cand
        )
   SELECT 'missing_in_candidate', count(*)
   FROM (SELECT * FROM orig_numbered EXCEPT ALL SELECT * FROM cand_numbered) AS m
   UNION ALL
   SELECT 'extra_in_candidate', count(*)
   FROM (SELECT * FROM cand_numbered EXCEPT ALL SELECT * FROM orig_numbered) AS e
   ```

   Si el multiconjunto ya falló, no se ejecuta la comprobación posicional. `order_verified=True` cuando la comprobación posicional se ejecutó (haya pasado o no); en reordenamiento, `is_equivalent=False` y `error_detail="ROW_ORDER_MISMATCH"`.

Precedencia de `warning`: `MAX_EQUIVALENCE_ROWS_EXCEEDED` antes que `NON_DETERMINISTIC_ORDER`.

#### `introspect_tables(table_names)`

Con el pool `ro`:

1. Ejecutar `RELATIONS_SQL`, `COLUMNS_SQL`, `INDEXES_SQL` y `STATS_SQL` con `table_names` como único parámetro.
2. Devolver solo las tablas existentes en `public` incluidas en `table_names`; las inexistentes se omiten. `SchemaSnapshot.tables` se ordena por `table_name`.
3. `estimated_rows = max(0, round(reltuples))`; `total_size_bytes` desde `pg_total_relation_size`.
4. `columns`: `"<attname> <format_type>"` y sufijo `" NOT NULL"` cuando `attnotnull`; orden por `attnum`.
5. `indexes`: `pg_indexes.indexdef` ordenado por `indexname`.
6. `key_stats`: `"<attname> n_distinct=<n_distinct> null_frac=<null_frac>"`; orden por `attname`.

#### Mapeo psycopg

Orden de captura, de específico a genérico:

| Excepción psycopg | Excepción propia |
| :--- | :--- |
| `QueryCanceled`, `LockNotAvailable` | `SandboxTimeoutError` (`TIMEOUT`) |
| `DatatypeMismatch` | `SandboxSchemaMismatchError` (`SCHEMA_MISMATCH`) |
| `SyntaxError`, `UndefinedColumn` y resto de `psycopg.Error` | `SandboxRuntimeError` (`RUNTIME_ERROR`) |

Se lanza con `raise ... from None` y mensaje saneado (`tipo + SQLSTATE + message_primary`). Sin DSN ni credenciales.

### E) `__init__.py`

- `src/pg_optima/infra/__init__.py`: vacío si falta.
- `src/pg_optima/infra/postgres/__init__.py`: exporta únicamente `PostgresSandboxExecutor`.

### F) Tests obligatorios (Gate 1)

Los escribe Gate 1. El implementador no los toca.

### G) Gate 2

Comandos exactos en la sección «Gate 2». Sin push ni merge.

---

## Matriz de tests obligatorios (Gate 1)

Cada fila debe existir como test nombrado antes de implementar el comportamiento correspondiente.

| Caso | Archivo | Entrada / setup | Resultado esperado |
| :--- | :--- | :--- | :--- |
| Equivalencia aceptada | `test_equivalence_oracle.py` | Original `SELECT id FROM orders WHERE status = 'paid'`; candidata equivalente con alias | `is_equivalent=True`, `missing=0`, `extra=0` |
| WHERE sutil | `test_equivalence_oracle.py` | Candidata con `status = 'shipped'` | `is_equivalent=False`, al menos un contador `> 0` |
| Duplicados | `test_equivalence_oracle.py` | Original `SELECT customer_id FROM orders WHERE customer_id < 20`; candidata `SELECT DISTINCT customer_id ...` (mismo filtro) | `is_equivalent=False`, diferencia de multiconjunto |
| Esquema incompatible | `test_equivalence_oracle.py` | Original `SELECT 1`; candidata `SELECT 1, 2` | `SandboxSchemaMismatchError` (`SCHEMA_MISMATCH`) |
| Índice mejora | `test_sandbox_executor.py` | Baseline `WHERE customer_id = <selectivo>`; `CREATE INDEX` temporal sobre `orders(customer_id)` | Métricas candidatas con menos buffers que baseline |
| Índice no persiste | `test_sandbox_executor.py` | Tras medir con índice temporal, consultar `pg_indexes` | `count(*) == 0` para el índice temporal |
| Equivalencia con índice no persiste | `test_equivalence_oracle.py` | `check_equivalence(..., proposed_indexes=["CREATE INDEX ..."])` | Resultado correcto y índice temporal ausente en `pg_indexes` |
| Timeout sin romper pool | `test_sandbox_executor.py` | `measure_explain("SELECT pg_sleep(6)")` y después `SELECT 1` | `SandboxTimeoutError` (`TIMEOUT`) y segunda llamada OK |
| ORDER BY posicional | `test_equivalence_oracle.py` | Filas selectivas `ORDER BY id` vs `ORDER BY id DESC`, `preserve_order=True` | `is_equivalent=False`, `order_verified=True`, `error_detail="ROW_ORDER_MISMATCH"` |
| LIMIT sin ORDER BY | `test_equivalence_oracle.py` | Original y candidata `SELECT id FROM orders LIMIT 10` | `warning="NON_DETERMINISTIC_ORDER"`, `is_equivalent=True` por recuento, `order_verified=False` |
| `max_equivalence_rows` | `test_equivalence_oracle.py` | `Settings(max_equivalence_rows=5)`; SQL de 200k filas | `is_equivalent=False`, `warning="MAX_EQUIVALENCE_ROWS_EXCEEDED"`, contadores `0` |
| Introspección acotada | `test_sandbox_executor.py` | `introspect_tables(["orders"])` | Solo `orders`; `id bigint NOT NULL`, `paid_at timestamp with time zone`, índice `orders_pkey`, stats de `status` |
| Rollback si creación falla | `test_sandbox_executor.py` | `CREATE INDEX tmp_ok ON orders (customer_id)` seguido de `CREATE INDEX tmp_bad ON orders (does_not_exist)` | `SandboxRuntimeError`; ni `tmp_ok` ni `tmp_bad` existen en `pg_indexes` |
| Rollback si consulta falla | `test_sandbox_executor.py` | Índice válido + SQL con columna inexistente | `SandboxRuntimeError`; el índice temporal no existe en `pg_indexes` |

Regla: los tests de integración usan `sandbox_db` real y se saltan si no está disponible (mismo patrón que `tests/integration/test_seed_invariants.py`). Gate 2 debe ejecutarlos con el stack levantado, no aceptar `skipped`.

---

## Orden de ejecución

1. Gate 1 escribe los tests de integración y los ve fallar (`ModuleNotFoundError` o `AttributeError`, nunca un pass vacío).
2. Implementar `protocols.py`, `queries.py` y `sandbox.py` en ese orden.
3. Ajustar hasta GREEN de los tests de integración.
4. Ejecutar Gate 2 completo con `sandbox_db` levantado.
5. Verificar alcance: solo archivos listados, sin `pyproject.toml`, `uv.lock`, `core/`, `config/` ni tests modificados por el implementador.

---

### Task 1: Marker de seed, healthcheck y wipe documentado

**Files:**

- Modify: `sandbox/init/03-seed.sql`
- Modify: `docker-compose.yml`
- Modify: `README.md`

- [ ] **Step 1: Añadir el marker al final del seed**

Insertar exactamente el bloque de la decisión A después de `GRANT SELECT ON ALL TABLES IN SCHEMA public TO sandbox_ro;` y antes de `RESET ROLE;`. No mover el `GRANT`.

- [ ] **Step 2: Sustituir el healthcheck de `sandbox_db`**

Usar el bloque YAML de la decisión A. Mantener `interval: 3s`, `timeout: 3s`; ajustar `start_period` y `retries` según la decisión A.

- [ ] **Step 3: Documentar el wipe en `README.md`**

Añadir una sección breve: cambiar `sandbox/init/*.sql` o el healthcheck requiere `docker compose down -v` + `docker compose up -d --build`; `app_db` se reconstruye con migraciones y `sandbox_db` con el seed determinista. Advertir de que `down -v` borra ambos volúmenes.

- [ ] **Step 4: Verificar healthcheck y marker**

```bash
docker compose config
docker compose down -v
docker compose up -d --build
docker compose ps
docker compose exec -T sandbox_db psql "postgresql://sandbox_admin:sandbox_admin@127.0.0.1:5432/sandbox" -tAc "SELECT count(*) FROM seed_complete"
```

Expected: `sandbox_db` en `healthy`; count `1`.

- [ ] **Step 5: Verificar que el marker no es legible por `sandbox_ro`**

```bash
docker compose exec -T sandbox_db psql "postgresql://sandbox_admin:sandbox_admin@127.0.0.1:5432/sandbox" -tAc "SELECT has_table_privilege('sandbox_ro', 'seed_complete', 'SELECT')"
```

Expected: `f`.

**Done:** el healthcheck solo pasa con servidor TCP y marker presente; el wipe está documentado.

---

### Task 2: Protocolos y excepciones tipadas

**Files:**

- Create: `src/pg_optima/infra/__init__.py`
- Create: `src/pg_optima/infra/protocols.py`

- [ ] **Step 1: Crear `infra/__init__.py` vacío**

- [ ] **Step 2: Implementar `protocols.py`**

Copiar las firmas exactas de la decisión B. Sin `@runtime_checkable`, sin métodos adicionales, sin implementaciones.

- [ ] **Step 3: Verificar importación y tipos**

```bash
uv run python -c "from pg_optima.infra.protocols import AuditRepository, LLMProvider, SandboxExecutor, SandboxError, SandboxRuntimeError, SandboxSchemaMismatchError, SandboxTimeoutError; print('ok')"
uv run ty check src/pg_optima/infra/protocols.py
```

Expected: `ok` y sin errores de tipos.

**Done:** contratos y excepciones disponibles; `failure_code` correcto en cada subclase.

---

### Task 3: Consultas de catálogo parametrizadas

**Files:**

- Create: `src/pg_optima/infra/postgres/__init__.py` (vacío hasta Task 7)
- Create: `src/pg_optima/infra/postgres/queries.py`

- [ ] **Step 1: Implementar las cuatro constantes**

Copiar `RELATIONS_SQL`, `COLUMNS_SQL`, `INDEXES_SQL` y `STATS_SQL` de la decisión C. Sin f-strings, sin `format`, sin identificadores interpolados.

- [ ] **Step 2: Verificar que el módulo no construye SQL dinámico**

```bash
rg -n "f\"|f'|\\.format\\(|% \\(" src/pg_optima/infra/postgres/queries.py
```

Expected: sin coincidencias.

- [ ] **Step 3: Verificar tipos**

```bash
uv run ty check src/pg_optima/infra/postgres/queries.py
```

Expected: sin errores.

**Done:** solo SQL de catálogo con un único parámetro `list[str]` por consulta.

---

### Task 4: Esqueleto de `PostgresSandboxExecutor`

**Files:**

- Create: `src/pg_optima/infra/postgres/sandbox.py`

- [ ] **Step 1: Crear la clase y los pools**

Implementar `__init__(self, settings: Settings)`, dos `ConnectionPool` separados (ro y ddl), `close()` idempotente, `__enter__`/`__exit__`. No abrir conexión a `app_db`.

- [ ] **Step 2: Implementar la traducción de errores**

Función privada que reciba `psycopg.Error` y devuelva la excepción propia según la tabla de la decisión D. Mensaje saneado: `f"{type(exc).__name__}: SQLSTATE {exc.sqlstate}: {exc.diag.message_primary}"`; nunca `str(exc)` ni DSN.

- [ ] **Step 3: Verificar ausencia de `COMMIT` y de `app_db`**

```bash
rg -n "\\.commit\\(|execute\\([^)]*COMMIT" src/pg_optima/infra/postgres/sandbox.py
rg -n "app_db|PGOPTIMA_APP_DB|app_db_dsn" src/pg_optima/infra
```

Expected: sin coincidencias en ambos comandos.

**Done:** executor construible, cerrable dos veces sin error y con mapeo de errores centralizado.

---

### Task 5: `measure_explain`

**Files:**

- Modify: `src/pg_optima/infra/postgres/sandbox.py`

- [ ] **Step 1: Implementar la ruta sin índices**

Transacción `ro`, `SET TRANSACTION READ ONLY`, `set_config` de statement/lock timeout y `search_path`, warmup + 3 mediciones, `analyze_plan` y `median_metrics`.

- [ ] **Step 2: Implementar la ruta con índices**

Transacción `ddl` con `autocommit=False`, `SET LOCAL` equivalentes con `sandbox_index_timeout_ms`, `CREATE INDEX` en orden, `ANALYZE` por tabla extraída con sqlglot, medición en la misma conexión y `conn.rollback()` incondicional en `finally`.

- [ ] **Step 3: Verificar GREEN**

```bash
uv run pytest tests/integration/test_sandbox_executor.py -v
```

Expected: pasan los casos de medición, mejora, no persistencia del índice, timeout y rollback por fallo de consulta.

**Done:** mediciones reproducibles; ningún índice sobrevive a la llamada.

---

### Task 6: `check_equivalence`

**Files:**

- Modify: `src/pg_optima/infra/postgres/sandbox.py`

- [ ] **Step 1: Implementar preflight y guard de filas**

`SELECT * FROM (<sql>) AS q LIMIT 0` para ambas SQL; comparar número de columnas. Contar ambas CTEs con `LIMIT max_equivalence_rows + 1`; fail-closed con `MAX_EQUIVALENCE_ROWS_EXCEEDED`.

- [ ] **Step 2: Implementar LIMIT sin ORDER BY**

Usar `sql_guard.validate_input_sql(original_sql).has_limit_without_order`; devolver `NON_DETERMINISTIC_ORDER` y comparar solo recuentos.

- [ ] **Step 3: Implementar multiconjunto y posición**

Doble `EXCEPT ALL` bidireccional; si `preserve_order=True` y ORDER BY determinista, `ROW_NUMBER() OVER ()` + doble `EXCEPT ALL`. `order_verified=True` solo si la comprobación posicional se ejecutó.

- [ ] **Step 4: Implementar la ruta con índices**

Con `proposed_indexes` no vacío, repetir creación + `ANALYZE` + toda la verificación dentro de la transacción `ddl`, con `rollback()` incondicional en `finally`.

- [ ] **Step 5: Verificar GREEN**

```bash
uv run pytest tests/integration/test_equivalence_oracle.py -v
```

Expected: pasan equivalencia, WHERE sutil, duplicados, esquema incompatible, ORDER BY posicional, LIMIT sin ORDER BY y `max_equivalence_rows`.

**Done:** oráculo determinista y fail-closed; sin DDL persistente.

---

### Task 7: Introspección y exports

**Files:**

- Modify: `src/pg_optima/infra/postgres/sandbox.py`
- Modify: `src/pg_optima/infra/postgres/__init__.py`

- [ ] **Step 1: Implementar `introspect_tables`**

Ejecutar las cuatro consultas con el pool `ro` y el parámetro `table_names`. Construir `TableSchemaInfo` con el formato congelado de la decisión D.

- [ ] **Step 2: Exportar el executor**

`src/pg_optima/infra/postgres/__init__.py`:

```python
from pg_optima.infra.postgres.sandbox import PostgresSandboxExecutor

__all__ = ["PostgresSandboxExecutor"]
```

- [ ] **Step 3: Verificar GREEN de introspección**

```bash
uv run pytest tests/integration/test_sandbox_executor.py -v -k introspect
```

Expected: solo `orders`, tipos, nulabilidad, índices y stats correctos.

**Done:** `SchemaSnapshot` acotado a las tablas pedidas y export público mínimo.

---

### Task 8: Gate 2 completo

**Files:** ninguno nuevo.

- [ ] **Step 1: Levantar el stack y ejecutar los tests de integración**

```bash
docker compose up -d
uv run pytest tests/integration -v
```

Expected: todos pasan; ninguno `skipped`. Los dos archivos nuevos de Fase 2 quedan cubiertos por este comando.

- [ ] **Step 2: Suite completa y cobertura**

```bash
uv run pytest -q
uv run pytest tests/integration/test_sandbox_executor.py tests/integration/test_equivalence_oracle.py --cov=pg_optima.infra.postgres --cov-report=term-missing --cov-fail-under=85
```

Expected: suite verde; cobertura de `pg_optima.infra.postgres` >= 85 % (reportar el porcentaje exacto).

- [ ] **Step 3: Linters, type-checker y hooks**

```bash
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run prek run --all-files
uvx bandit -r src
```

Expected: todos sin errores ni hallazgos. Si `bandit` marca B608 en un wrapper de SQL ya validado por `sql_guard`, justificar con `# nosec B608` en esa línea exacta; no silenciar el resto del módulo.

- [ ] **Step 4: Verificar marker, privilegios y aislamiento**

```bash
docker compose ps
docker compose exec -T sandbox_db psql "postgresql://sandbox_admin:sandbox_admin@127.0.0.1:5432/sandbox" -tAc "SELECT count(*) FROM seed_complete"
docker compose exec -T sandbox_db psql "postgresql://sandbox_admin:sandbox_admin@127.0.0.1:5432/sandbox" -tAc "SELECT rolname, rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname IN ('sandbox_ro', 'sandbox_ddl') ORDER BY rolname"
docker compose exec -T sandbox_db psql "postgresql://sandbox_admin:sandbox_admin@127.0.0.1:5432/sandbox" -tAc "SELECT count(*) FROM pg_indexes WHERE schemaname = 'public'"
rg -n "app_db|PGOPTIMA_APP_DB|app_db_dsn" src/pg_optima/infra
rg -n "\\.commit\\(|execute\\([^)]*COMMIT" src/pg_optima/infra/postgres/sandbox.py
```

Expected: healthcheck `healthy`; marker `1`; ambos roles `f|f|f`; 7 índices públicos (el marker no añade índice); sin rutas a `app_db`; sin llamadas a `commit` ni `COMMIT` ejecutado.

- [ ] **Step 5: Revisar alcance**

```bash
git status --short
git diff --stat main...HEAD
```

Expected: solo `sandbox/init/03-seed.sql`, `docker-compose.yml`, `README.md`, `docs/superpowers/plans/2026-12-10-phase-2-sandbox.md` y los cinco archivos de `src/pg_optima/infra/`. Sin cambios en `pyproject.toml`, `uv.lock`, `prek.toml`, `src/pg_optima/core/`, `src/pg_optima/config/` ni tests.

**Done:** Gate 2 en verde y Fase 2 cerrada.

---

## Criterios de aceptación de la fase

1. `seed_complete` existe con una fila al final del seed, no hereda `SELECT` para `sandbox_ro` y el healthcheck exige `pg_isready -h 127.0.0.1` + marker.
2. El wipe `docker compose down -v` + `up -d --build` está documentado y `app_db` se reconstruye con migraciones.
3. `protocols.py` contiene exactamente `SandboxExecutor`, `LLMProvider`, `AuditRepository` y las cuatro excepciones tipadas, sin métodos extra.
4. `queries.py` contiene solo las cuatro consultas de catálogo parametrizadas; ningún nombre de tabla interpolado.
5. `PostgresSandboxExecutor` usa pools separados, cierra de forma idempotente, mide con warmup + 3 corridas y devuelve medianas.
6. Toda transacción `ddl` hace `rollback()` incondicional; ningún índice temporal persiste, incluso si creación o consulta fallan.
7. `check_equivalence` implementa preflight, guard de filas fail-closed, `NON_DETERMINISTIC_ORDER`, multiconjunto bidireccional y verificación posicional.
8. Los tests de la matriz de Gate 1 pasan contra `sandbox_db` real.
9. Cobertura de `pg_optima.infra.postgres` >= 85 %.
10. `pytest`, `ruff check`, `ruff format --check`, `ty check`, `prek` y `bandit` pasan; sin push ni merge.
