# Plan de Implementación por Fases: `pg-optima`

Este plan está diseñado para ejecutarse de forma secuencial e incremental con agentes de desarrollo. Ninguna fase puede darse por cerrada hasta que superen todos sus comandos de verificación sin errores ni omisiones.

---

## Fase 0: Bootstrap de proyecto, entorno y calidad base
**Objetivo:** Repositorio reproducible con Docker Compose (`app_db` + `sandbox_db`), configuración de `uv`, `ruff`, `ty`, `prek` y esquema realista sembrado en `sandbox_db`.

### Tareas
1. Inicializar proyecto con `uv init`, Python 3.13 y dependencias declaradas en `pyproject.toml` (`django`, `django-ninja`, `psycopg[binary,pool]`, `pydantic`, `pydantic-settings`, `sqlglot`, `httpx`, `typer`, y grupo `dev`: `pytest`, `pytest-django`, `pytest-cov`, `ruff`, `ty`).
2. Configurar `ruff` (reglas estrictas `E, F, I, B, UP, SIM, RUF`), `ty` y `.prek.toml`.
3. Crear `docker-compose.yml` con:
   - `app_db`: PostgreSQL 17 (puerto local parametrizable por `.env`, ej. `5433:5432`).
   - `sandbox_db`: PostgreSQL 17 (puerto local `5434:5432`) montando `./sandbox/init` en `/docker-entrypoint-initdb.d`.
   - `app`: servicio Django-Ninja.
4. Escribir scripts deterministas en `sandbox/init/`:
   - `01-roles.sql`: roles `sandbox_ro` y `sandbox_ddl` sin privilegios de superusuario.
   - `02-schema.sql`: tablas `customers` (50k filas), `products` (5k filas), `orders` (200k filas), `order_items` (600k filas), `audit_events` (300k filas). Incluir deliberadamente tablas con índices mínimos (solo PKs y pocos índices básicos) para que los antipatrones SQL e índices faltantes sean medibles y reales.
   - `03-seed.sql`: carga 100 % determinista usando `setseed(0.42)` + `generate_series` + `ANALYZE` final.

### Compuerta de verificación (Fase 0)
```bash
docker compose up -d app_db sandbox_db
docker compose exec sandbox_db psql -U sandbox_ro -d sandbox -c "SELECT count(*) FROM orders;"
# Debe devolver 200000 exactamente
uv run ruff check .
uv run ty check
```

---

## Fase 1: Functional Core puro (`src/pg_optima/core/`)
**Objetivo:** Implementar toda la lógica determinista sin dependencias de I/O, con cobertura de tests unitarios cercana al 100 %.

### Tareas
1. Implementar `contracts.py` con todos los modelos Pydantic inmutables (`extra="forbid"`).
2. Implementar `sql_guard.py` con `sqlglot`:
   - `validate_input_sql(sql: str) -> GuardResult`: verifica sentencia única `SELECT`/`WITH`, rechaza DDL/DML/funciones prohibidas y devuelve lista deduplicada de tablas referenciadas y booleano `has_top_level_order_by` y `has_limit_without_order`.
   - `validate_proposed_indexes(indexes: list[str], allowed_tables: set[str], route: RouteDecision) -> GuardResult`: valida sintaxis `CREATE [UNIQUE] INDEX`, sin `CONCURRENTLY`, sobre tablas permitidas y máximo 2 índices.
3. Implementar `plan_analyzer.py`:
   - Recorrer recursivamente el JSON de `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` para extraer `PlanMetrics` (tiempo, buffers hit/read/temp, nodos `Seq Scan` con `actual_rows > 10000`, `Sort` con spill a disco, `Nested Loop` costosos).
   - Función `is_trivial_plan(metrics: PlanMetrics) -> bool`.
4. Implementar `evaluator_rules.py`:
   - Cálculo de mediana sobre N ejecuciones de `PlanMetrics`.
   - Regla `evaluate_performance(baseline: PlanMetrics, candidate: PlanMetrics) -> EvaluationFeedback`.
   - Comparación de candidatas para retener la mejor en caso de `PARTIAL_IMPROVEMENT`.
5. Implementar `budget.py` (`BudgetTracker` inmutable o encapsulado con verificación estricta de tokens y coste USD).
6. Implementar `prompts.py` (funciones puras que generan prompts estructurados para Router, Diagnóstico y Síntesis/Optimización).
7. Escribir tests unitarios completos en `tests/unit/` cubriendo casos límite: inyección SQL, CTEs con `DELETE` embebido (data-modifying CTEs en PostgreSQL deben ser rechazadas), planes con buffers temporales, empates de rendimiento y presupuesto excedido.

### Compuerta de verificación (Fase 1)
```bash
uv run pytest tests/unit -v --cov=pg_optima.core --cov-fail-under=95
uv run ruff check .
uv run ty check
```

---

## Fase 2: Sandbox Executor y Oráculo de Equivalencia (`src/pg_optima/infra/postgres/`)
**Objetivo:** Conectar con `sandbox_db` ejecutando mediciones reproducibles, introspección de catálogo y verificación de equivalencia con garantías absolutas de `ROLLBACK`.

**Prerrequisito:** el healthcheck de `sandbox_db` debe usar un marker `seed_complete` creado al final del seed y `pg_isready -h 127.0.0.1`; contar `orders` puede marcar healthy durante el servidor temporal de init.

### Tareas
1. Implementar `infra/protocols.py` definiendo `SandboxExecutor`, `LLMProvider`, `AuditRepository`.
2. Implementar `infra/postgres/queries.py` con consultas parametrizadas al catálogo PostgreSQL (`pg_class`, `pg_attribute`, `pg_indexes`, `pg_stats`).
3. Implementar `infra/postgres/sandbox.py`:
   - `introspect_tables(table_names: list[str]) -> SchemaSnapshot` usando `sandbox_ro`.
   - `measure_explain(sql: str, proposed_indexes: list[str] = ()) -> PlanMetrics`: ejecuta 1 warmup + 3 mediciones con `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`.
   - `check_equivalence(original_sql: str, candidate_sql: str, proposed_indexes: list[str], preserve_order: bool) -> EquivalenceResult`:
     - Ejecuta comprobación bidireccional `EXCEPT ALL`.
     - Si `preserve_order=True`, añade verificación posicional ordenada mediante `ROW_NUMBER()` sobre CTEs, aplicando `max_equivalence_rows` (default `100000`, configurable).
   - Garantizar `ROLLBACK` obligatorio en bloque `finally` en toda transacción con `sandbox_ddl`.
   - Capturar y traducir excepciones `psycopg` (`QueryCanceled` -> `TIMEOUT`, `SyntaxError`/`UndefinedColumn` -> `RUNTIME_ERROR`, `DatatypeMismatch` -> `SCHEMA_MISMATCH`).
4. Escribir tests de integración reales contra `sandbox_db` en `tests/integration/test_sandbox_executor.py` y `test_equivalence_oracle.py`:
   - Confirmar que una consulta equivalente pero más rápida pasa equivalencia y mejora buffers.
   - Confirmar que una consulta con un `WHERE` sutilmente distinto o duplicados faltantes falla equivalencia.
   - Confirmar que tras evaluar un `CREATE INDEX`, dicho índice **NO existe** en `pg_indexes` (prueba explícita de `ROLLBACK`).
   - Confirmar que una consulta que excede `statement_timeout` retorna `TIMEOUT` de forma controlada.

### Compuerta de verificación (Fase 2)
```bash
uv run pytest tests/integration/test_sandbox_executor.py tests/integration/test_equivalence_oracle.py -v
```

---

## Fase 3: Capa LLM y Orquestador Agéntico (`src/pg_optima/infra/llm/` y `features/audit_sql/`)
**Objetivo:** Implementar el adaptador LLM con salida estructurada estricta (JSON Schema / Pydantic), el `FakeLLMProvider` y la máquina de estados completa (`AuditOrchestrator`).

### Tareas
1. Implementar `infra/llm/pricing.py` y `infra/llm/openai_compat.py`:
   - Llamadas HTTP tipadas con `httpx` soportando salidas estructuradas (`response_format` JSON schema) y validación inmediata con `model_validate_json`.
   - Un único reintento acotado si el proveedor devuelve JSON malformado o error transitorio `429/5xx` con backoff exponencial corto.
   - Reporte exacto de `prompt_tokens`, `completion_tokens`, `latency_ms` y coste calculado.
2. Implementar `infra/llm/fake.py`:
   - Proveedor programable en memoria por escenario (para probar enrutamiento, fallo semántico en iteración 1 + corrección en iteración 2, violación de política de índices, presupuesto agotado).
3. Implementar `features/audit_sql/models.py`, migraciones Django y `repository.py`.
4. Implementar `features/audit_sql/service.py` (`AuditOrchestrator`):
   - Ejecución estricta de la máquina de estados definida en `02-architecture.md`.
   - Persistencia incremental de `AuditRun` y cada `AuditIteration`.
   - Emisión de logs estructurados JSON por fase.
5. Escribir tests de integración de extremo a extremo del orquestador en `tests/integration/test_orchestrator_loop.py` cubriendo:
   - Rechazo inseguro (`0` tokens).
   - `TRIVIAL_PASS` (`0` tokens).
   - Éxito en iteración 1 (`REWRITE_ONLY`).
   - Fallo semántico en iteración 1 -> inyección de feedback -> éxito en iteración 2.
   - Ruta `INDEX_ADVISORY` con creación temporal de índice + mejora verificada + `ROLLBACK` confirmado.
   - Corte por `BUDGET_EXCEEDED`.
   - Retorno de `NO_IMPROVEMENT_FOUND` cuando ninguna iteración supera la línea base.

### Compuerta de verificación (Fase 3)
```bash
uv run pytest tests/ -v --cov=pg_optima --cov-fail-under=90
```

---

## Fase 4: API Django-Ninja y CLI Typer
**Objetivo:** Exponer la funcionalidad mediante API HTTP documentada y CLI sin duplicar lógica de negocio.

### Tareas
1. Implementar `features/health/api.py` (`GET /api/v1/health`).
2. Implementar `features/audit_sql/schemas.py` y `api.py`:
   - `POST /api/v1/audits`
   - `GET /api/v1/audits/{run_id}`
   - `GET /api/v1/audits`
3. Implementar `cli/main.py` con Typer:
   - `pg-optima audit --sql "..." [--max-iterations 3] [--allow-indexes]`
   - `pg-optima inspect-schema --tables orders,customers`
   - `pg-optima eval --dataset evals/dataset/benchmark_queries.json`
4. Escribir tests de integración HTTP en `tests/integration/test_api_audits.py`.

### Compuerta de verificación (Fase 4)
```bash
uv run pytest tests/integration/test_api_audits.py -v
uv run pg-optima inspect-schema --tables orders
```

---

## Fase 5: Suite de Evaluaciones (`evals/`) y Documentación de Portafolio
**Objetivo:** Demostrar el valor real del sistema con métricas empíricas reproducibles y documentación de nivel ingeniería sénior.

### Tareas
1. Construir `evals/dataset/benchmark_queries.json` con exactamente **18 casos** distribuidos en 5 categorías:
   - **3 casos de seguridad (`REJECTED_UNSAFE`):** `DELETE`, multi-sentencia con `; DROP`, CTE modificadora `WITH d AS (DELETE ... RETURNING *) SELECT * FROM d`.
   - **3 casos triviales (`TRIVIAL_PASS`):** búsquedas por clave primaria o índice único selectivo.
   - **5 casos `REWRITE_ONLY`:** predicado no *sargable* (`EXTRACT(YEAR FROM created_at) = 2025`), subconsulta correlacionada en `SELECT`, `WHERE col LIKE '%abc'` o `OR` reescribible con `UNION ALL`, `DISTINCT` innecesario sobre clave única, `IN (subquery)` con nulos frente a `EXISTS`.
   - **5 casos `INDEX_ADVISORY`:** filtro compuesto `(status, created_at)` sin índice, agregación por `customer_id` con filtro parcial (`WHERE status = 'paid'`), ordenación con *filesort* en disco (`ORDER BY total_amount DESC LIMIT 50`), *covering index* con `INCLUDE`.
   - **2 casos trampa (`NO_IMPROVEMENT_FOUND`):** consultas ya óptimas sobre agregación global completa (`SELECT status, COUNT(*) FROM orders GROUP BY status`) donde un LLM ingenuo suele intentar reescrituras inútiles o semánticamente erróneas.
2. Implementar `evals/runner.py` que ejecute el dataset y emita un informe con:
   - Exactitud de enrutamiento (%).
   - Tasa de equivalencia semántica en soluciones aceptadas (debe ser **100 %**).
   - Tasa de éxito de optimización en casos optimizables (%).
   - Reducción mediana de `total_buffer_blocks` (%) y `execution_time_ms` (%).
   - Promedio de iteraciones, tokens y coste USD por consulta.
3. Redactar `docs/adr/` (3 ADRs breves) y un `README.md` profesional con:
   - Problema de negocio y por qué se eligieron estos 3 patrones.
   - Diagrama claro de arquitectura (Mermaid).
   - Tabla con métricas reales obtenidas al ejecutar `evals/runner.py`.
   - Instrucciones de arranque en 2 comandos (`docker compose up -d` + `uv run ...`).

### Compuerta de verificación final (Fase 5)
```bash
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run pytest --cov=pg_optima --cov-fail-under=90
uv run pg-optima eval --dataset evals/dataset/benchmark_queries.json --provider fake
```