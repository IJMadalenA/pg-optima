# Fase 3 — Capa LLM y Orquestador Agéntico: Plan de Implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implementar `infra/llm/` (pricing, proveedor OpenAI-compatible, fake) y la máquina de estados completa `AuditOrchestrator` en `features/audit_sql/`, con persistencia Django incremental, contabilidad exacta de tokens/coste y tests RED/GREEN reproducibles sin red real.

**Architecture:** Functional Core / Imperative Shell. `core/` no se toca. `infra/llm/` implementa el puerto `LLMProvider`; `features/audit_sql/` implementa modelos, repositorio y el orquestador que compone `sql_guard`, `plan_analyzer`, `evaluator_rules`, `budget`, `prompts` y los puertos `SandboxExecutor`/`AuditRepository`. El orquestador cablea `validate_input_sql` y `validate_proposed_indexes` antes de tocar el sandbox; el guard del executor es solo defensa en profundidad.

**Tech Stack:** Python 3.13, uv, Django 5.2, django-ninja, PostgreSQL 17, psycopg 3, httpx 0.28, pydantic 2, sqlglot 30, pytest 9, pytest-django, ruff, ty, prek, bandit.

**Fuente de verdad:** `docs/01-spec.md` (§3), `docs/02-architecture.md` (§4–§7), `docs/03-implementation-plan.md` (Fase 3), `docs/04-decisions.md`.

**Rama:** `feat/phase-3-orchestrator`, creada desde `main` en `f756b8b`.

**Alcance:**
- Crear `src/pg_optima/infra/llm/{__init__.py,pricing.py,openai_compat.py,fake.py}`.
- Extender `src/pg_optima/infra/protocols.py`: `LLMUsage` tipado y `last_usage` en `LLMProvider`; documentar el contrato. No cambiar las firmas de los tres métodos.
- Crear `src/pg_optima/features/__init__.py`, `features/audit_sql/{__init__.py,apps.py,models.py,repository.py,service.py,migrations/__init__.py}` y la migración `0001_initial.py`.
- Añadir la app a `INSTALLED_APPS` en `src/pg_optima/config/settings.py`.
- Tests: `tests/unit/test_pricing.py`, `tests/unit/test_openai_compat.py`, `tests/unit/test_fake_llm.py`, `tests/unit/test_audit_service_rules.py`, `tests/integration/test_orchestrator_loop.py`, `tests/integration/test_audit_repository.py`. **Los escribe Gate 1.** El implementador no crea, edita ni debilita tests.

**Fuera de alcance:**
- API Django-Ninja, CLI, evals, telemetría structlog (Fase 4/5).
- Cambios en `core/`, `infra/postgres/`, `pyproject.toml`, `uv.lock`, `prek.toml`, `docker-compose.yml`.
- Red real, API keys reales, nuevas dependencias, `push`, `merge`, `COMMIT` en el sandbox.

## Decisiones congeladas

No se renegocian durante la implementación.

### A) Contabilidad de uso (`infra/protocols.py`)

```python
@dataclass(frozen=True)
class LLMUsage:
    model: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    cost_usd: Decimal
```

`__post_init__` valida: `model` no vacío, tokens y latencia >= 0, coste finito y >= 0. `LLMProvider` añade:

```python
@property
def last_usage(self) -> LLMUsage | None: ...
```

Contrato: el provider pone `last_usage = None` al iniciar cada llamada y lo asigna **solo** tras una respuesta válida. El orquestador lee `last_usage` inmediatamente después de cada llamada; si es `None`, falla cerrado con `LLMProviderError`. No se estiman tokens por longitud de texto.

### B) `infra/llm/pricing.py`

- `ModelPrice(input_per_1m: Decimal, output_per_1m: Decimal)`.
- Tabla exacta: `gpt-4o-mini` = 0.15 / 0.60 USD por 1M; `gpt-4o` = 2.50 / 10.00 USD por 1M.
- `get_price(model: str) -> ModelPrice` lanza `UnknownModelError(ValueError)` si el modelo no está en la tabla.
- `calculate_cost_usd(model, prompt_tokens, completion_tokens) -> Decimal` calcula con `Decimal` entero: `(prompt * input + completion * output) / Decimal(1_000_000)`, sin floats, y valida tokens >= 0.
- Un modelo desconocido debe fallar **antes** de cualquier HTTP.

### C) `infra/llm/openai_compat.py`

`OpenAICompatibleProvider(settings, *, client: httpx.Client | None = None, sleep: Callable[[float], None] = time.sleep)`.

- POST `{llm_base_url}/chat/completions`, `httpx` tipado, timeout `settings.llm_timeout_s` (30 s).
- `response_format` JSON schema estricto: `{"type": "json_schema", "json_schema": {"name": <schema>, "strict": True, "schema": Model.model_json_schema()}}`, `temperature: 0`.
- Respuesta validada con `Model.model_validate_json(content)`; `usage.prompt_tokens` y `usage.completion_tokens` exactos; latencia medida con `time.perf_counter()`.
- Exactamente **un** reintento (máximo dos intentos) solo para JSON malformado/validación Pydantic, HTTP 429 y HTTP 5xx. Backoff corto configurable (default `0.25` s) usando el callable `sleep` inyectado. No reintentar 400/401/403/404/422, timeouts ni errores de red.
- Fallo no reintentable o segundo fallo: `LLMProviderError` (subclase de `RuntimeError`) con mensaje que solo incluye estado HTTP o tipo de error, nunca body, prompt, API key ni DSN.
- Modelos por método: `llm_router_model`, `llm_diagnosis_model`, `llm_synthesis_model`. Cada método construye sus mensajes con `core/prompts.py` y valida `RouterClassification`, `DiagnosticReport`, `OptimizationCandidate`.
- `Authorization: Bearer` solo si `llm_api_key` no es `None`; nunca loguear la key.
- `last_usage` por llamada; `close()` cierra solo el cliente creado internamente.

### D) `infra/llm/fake.py`

```python
class FakeLLMProvider:
    def __init__(
        self,
        *,
        route: RouterClassification,
        diagnosis: DiagnosticReport,
        candidates: Sequence[OptimizationCandidate],
        usage: LLMUsage | Sequence[LLMUsage] = DEFAULT_USAGE,
        failures: Mapping[str, Exception] | None = None,
    ) -> None: ...
```

- Sin red. `calls: list[FakeCall]`, con `method` y `feedback` recibido por `synthesize`.
- `candidates` se consume en orden; al agotarse repite la última (permite `max_iterations` 3 con un solo candidato). Lista vacía -> `LLMProviderError`.
- `usage` escalar o secuencia (la última se repite).
- `failures` por nombre de método (`classify_route`, `diagnose`, `synthesize`) lanza la excepción configurada; permite simular timeout persistente y fallos de router/diagnóstico.
- `last_usage` se actualiza por llamada. Escenarios cubiertos: fallo semántico iteración 1 + corrección iteración 2, violación de política de índices, presupuesto agotado.

### E) Persistencia (`features/audit_sql/models.py`, `apps.py`, migración, `repository.py`)

- `AuditRun` y `AuditIteration` con exactamente los campos de `docs/02-architecture.md` §7. `AuditRun.route` es `CharField(max_length=32, blank=True)` (puede quedar vacío si el fallo ocurre antes del router). `estimated_cost_usd` = `DecimalField(max_digits=10, decimal_places=6, default=Decimal("0"))`.
- `AuditSqlConfig(name="pg_optima.features.audit_sql")`; añadir `"pg_optima.features.audit_sql"` a `INSTALLED_APPS`.
- Migración `0001_initial.py` generada con `manage.py makemigrations audit_sql`; sin cambios pendientes.
- `DjangoAuditRepository` implementa el protocolo existente con semántica **upsert**: `save_run(mapping)` crea o actualiza por `id`; `save_iteration(run_id, mapping)` crea o actualiza por `(run_id, iteration_number)`; `get_run(run_id)` devuelve un mapping con `iterations` ordenadas. Documentar las claves del mapping en el docstring del protocolo. Se permiten ajustes mínimos al protocolo si el tipado lo exige, documentados.

### F) `features/audit_sql/service.py` (`AuditOrchestrator`)

Constructor: `AuditOrchestrator(provider, executor, repository, settings, logger=None)`.
Entrada: `run(sql, *, max_iterations=3, allow_index_advisory=True, max_tokens_per_run=None, max_cost_usd=None) -> AuditResult`.

Grafo exacto:
1. `SQL_GUARD`: `validate_input_sql` primero. Fallo -> `REJECTED` con `POLICY_VIOLATION`/`SYNTAX_ERROR`, 0 tokens, 0 sandbox.
2. `BASELINE_EXPLAIN`: `executor.measure_explain(original)` (1 warmup + 3 mediciones ya implementado). `is_trivial_plan` -> `TRIVIAL_PASS`, 0 tokens.
3. `SCHEMA_INTROSPECTION`: `executor.introspect_tables(guard.tables)` solo tablas del AST.
4. `LLM_ROUTER`: presupuesto comprobado antes; `classify_route`. Si `allow_index_advisory=False`, forzar `REWRITE_ONLY` después de la clasificación.
5. `LLM_DIAGNOSIS`: presupuesto antes; `diagnose`.
6. `OPTIMIZATION_LOOP` `i=1..clamp(max_iterations,1,5)`:
   - presupuesto antes de **cada** `synthesize`; si no queda, `BUDGET_EXCEEDED` sin llamada extra.
   - `synthesize` con feedback estructurado de iteraciones previas (historial acotado por `core/prompts.py`).
   - Gate AST/política: `validate_input_sql(candidate_sql)` y `validate_proposed_indexes(proposed_indexes, set(guard.tables), route)`. Fallo -> feedback `SYNTAX_ERROR`/`POLICY_VIOLATION`, sin sandbox.
   - Gate equivalencia: `executor.check_equivalence(original, candidate, indexes, preserve_order=guard.has_top_level_order_by)`. Fallo -> feedback `SEMANTIC_MISMATCH`/`SCHEMA_MISMATCH`/`TIMEOUT`/`RUNTIME_ERROR`.
   - Gate performance: `executor.measure_explain(candidate, indexes)` + `evaluate_performance`. Éxito -> `ACCEPTED`.
   - En `INDEX_ADVISORY` el executor crea el índice temporal y hace `ROLLBACK`; nunca se llama al sandbox con índices si la ruta es `REWRITE_ONLY`.
   - Persistir `AuditIteration` tras evaluar cada candidata.
7. Final: `ACCEPTED`; `PARTIAL_IMPROVEMENT` con la mejor candidata válida (`select_best_candidate`); `NO_IMPROVEMENT_FOUND`; `BUDGET_EXCEEDED`; `UNRECOVERABLE_ERROR` (infra/timeout persistente: `LLMProviderError`, timeout de baseline, dos timeouts consecutivos de candidata); `FAILED` (bug inesperado, mensaje solo con el tipo de excepción). `original_sql` se conserva siempre; `best_candidate_sql` solo para `ACCEPTED`/`PARTIAL_IMPROVEMENT`.
8. Acumular tokens/coste exactos de `last_usage` y persistir `total_prompt_tokens`, `total_completion_tokens`, `estimated_cost_usd`, `total_latency_ms`.
9. Logs JSON con stdlib (`logging.getLogger("pg_optima.audit")`): `run_id`, `phase`, `status`, `model`, `prompt_tokens`, `completion_tokens`, `latency_ms`, `cost_usd`, `iteration` cuando aplique. Nunca SQL, prompts, API key ni DSN.
10. `run_timeout_s` global: comprobar `time.monotonic()` antes de cada fase/llamada; expirado -> `UNRECOVERABLE_ERROR`.

### G) Presupuesto

`BudgetTracker` existente. Antes de cada llamada: si `remaining_tokens <= 0` o `remaining_cost_usd <= 0` -> `BUDGET_EXCEEDED` sin llamada. Tras la respuesta se cargan los valores exactos; si el cargo deja el tracker por encima del límite, el run termina inmediatamente en `BUDGET_EXCEEDED` (sobregiro máximo: una llamada). No se estima por longitud de texto.

### H) Resultado

`AuditResult` (dataclass frozen en `service.py`) con: `run_id`, `status`, `route`, `original_sql`, `baseline_metrics`, `best_candidate_sql`, `best_proposed_indexes`, `best_metrics`, `buffer_reduction_pct`, `time_reduction_pct`, `total_prompt_tokens`, `total_completion_tokens`, `estimated_cost_usd`, `total_latency_ms`, `error_message`, `iterations: list[AuditIterationResult]`. `AuditIterationResult` espeja los campos persistidos.

## Tareas

- [ ] **T1 — pricing.** `pricing.py` + `tests/unit/test_pricing.py`: coste exacto mini/4o, cero tokens, modelo desconocido sin HTTP, tokens negativos.
- [ ] **T2 — provider real.** `openai_compat.py` + `tests/unit/test_openai_compat.py` con `httpx.MockTransport`: éxito y `last_usage` exacto; JSON malformado -> 1 reintento; 429 -> 1 reintento; 5xx -> 1 reintento; 401/400 sin reintento; modelo desconocido sin HTTP; timeout sin reintento; JSON malformado dos veces -> error.
- [ ] **T3 — fake.** `fake.py` + `tests/unit/test_fake_llm.py`: secuencias de candidatas, feedback registrado, fallos por método, usage escalar/secuencia, sin red.
- [ ] **T4 — persistencia.** `models.py`, `apps.py`, migración, `repository.py` + `tests/integration/test_audit_repository.py`: roundtrip upsert run/iteración, `makemigrations --check` sin cambios, tablas creadas desde cero por pytest-django.
- [ ] **T5 — orquestador.** `service.py` con el grafo y `clamp_max_iterations`; `tests/unit/test_audit_service_rules.py` para el clamp (0->1, 5->5, 6->5).
- [ ] **T6 — e2e.** `tests/integration/test_orchestrator_loop.py` con los 7 escenarios de docs/03 y los extras: presupuesto antes de llamar, router/diagnóstico fallidos, timeout persistente, `allow_index_advisory=False` sin índices, logs JSON sin secretos, rollback real de índice.
- [ ] **T7 — Gate 2.** Ejecutar la compuerta completa y reportar PASS/REJECT con evidencia.

## Matriz de tests obligatoria

`tests/integration/test_orchestrator_loop.py` (Django DB + `sandbox_db` real vía `PostgresSandboxExecutor`, LLM fake):
1. `DELETE FROM orders` -> `REJECTED`, `POLICY_VIOLATION`, 0 tokens, 0 llamadas LLM, 0 sandbox.
2. `SELECT * FROM customers WHERE id = 42` -> `TRIVIAL_PASS`, 0 tokens, 0 llamadas LLM.
3. Self-join redundante sobre `orders` -> reescritura equivalente -> `ACCEPTED` en iteración 1, ruta `REWRITE_ONLY`.
4. Candidata semánticamente incorrecta en iteración 1 -> `EvaluationFeedback` -> candidata correcta en iteración 2 -> `ACCEPTED`.
5. `INDEX_ADVISORY` con `CREATE INDEX ... ON orders (customer_id, status)` -> mejora real, `ACCEPTED`, `to_regclass`/`pg_indexes` confirman rollback.
6. Presupuesto `max_tokens_per_run=120` con usage 60+0 por llamada -> `BUDGET_EXCEEDED` antes de la síntesis, exactamente 2 llamadas (router+diagnóstico).
7. `SELECT status, COUNT(*) FROM orders GROUP BY status` con candidata idéntica -> `NO_IMPROVEMENT_FOUND`, SQL original conservado.

Extras obligatorios:
- `max_tokens_per_run=0` -> `BUDGET_EXCEEDED` sin ninguna llamada LLM.
- Fallo de router y fallo de diagnóstico -> run persistido `UNRECOVERABLE_ERROR`, sin iteraciones (router) / con usage del router (diagnóstico).
- Timeout persistente del provider -> `UNRECOVERABLE_ERROR`.
- `allow_index_advisory=False` con router `INDEX_ADVISORY` y candidata con índice -> `POLICY_VIOLATION`, ninguna llamada al sandbox con índices, ningún índice persistido.
- Logs JSON por fase, `run_id`/`phase`/`status`, sin API key ni DSN.

`tests/unit/test_pricing.py`, `tests/unit/test_openai_compat.py`, `tests/unit/test_fake_llm.py`, `tests/unit/test_audit_service_rules.py`: sin Docker ni red.

## Comandos de verificación (Gate 2)

```bash
uv run python manage.py makemigrations --check --dry-run
docker compose exec -T app python manage.py migrate
uv run pytest tests/ -v --cov=pg_optima --cov-fail-under=90
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run prek run --all-files
uvx bandit -r src
```

Verificación adicional: `REJECTED`/`TRIVIAL_PASS` con 0 llamadas al provider y 0 tokens; presupuesto sin llamada extra; `pg_indexes` sin índices temporales tras `INDEX_ADVISORY`; logs sin secretos. Mutación: solo si la herramienta ya está instalada; no instalar nada. Si no existe, reportar `BLOCKED_MISSING_TOOL`.

## Riesgos

- El self-join de `orders` debe mejorar buffers de forma medible; si el planner lo optimiza, el test de éxito puede volverse `NO_IMPROVEMENT_FOUND`. Verificar con el sandbox real antes de fijar la query.
- `ty` sin django-stubs puede requerir `# ty: ignore[...]` puntuales en `models.py`/`repository.py`; no silenciar errores globalmente.
- La suite de integración necesita `app_db` y `sandbox_db` arriba; si Docker no está disponible, reportar `BLOCKED_MISSING_TOOL` con evidencia, no PASS.
