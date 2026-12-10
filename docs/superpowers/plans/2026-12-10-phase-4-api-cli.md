# Fase 4 — API Django-Ninja y CLI Typer: Plan de Implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Exponer la auditoría SQL ya implementada mediante una API HTTP documentada y una CLI ejecutable, sin duplicar lógica de negocio ni acoplar los endpoints a la construcción del proveedor LLM.

**Architecture:** Functional Core / Imperative Shell. `core/`, `infra/` y `features/audit_sql/service.py` no se modifican salvo lo imprescindible para exponerlos. Una capa de composición explícita (`composition.py`) construye provider, executor, repositorio y orquestador. La API y la CLI consumen esa composición; los tests la sustituyen mediante settings de Django, sin monkeypatch sobre la unidad bajo test.

**Tech Stack:** Python 3.13, uv, Django 5.2, django-ninja, PostgreSQL 17, psycopg 3, pydantic 2, Typer 0.29, pytest 9, pytest-django, ruff, ty, prek, bandit.

**Fuente de verdad:** `docs/01-spec.md` (§3, §5), `docs/02-architecture.md` (§7, §8), `docs/03-implementation-plan.md` (Fase 4), `docs/04-decisions.md`.

**Rama:** `feat/phase-4-api-cli`, creada desde `8625add` (`docs: mark phase 3 complete`).

**Alcance:**
- Crear `src/pg_optima/features/health/{__init__.py,api.py}`.
- Crear `src/pg_optima/features/audit_sql/{schemas.py,api.py}`.
- Crear `src/pg_optima/composition.py`.
- Extender `src/pg_optima/cli/main.py` con `audit`, `inspect-schema` y `eval`, manteniendo `version` y el entrypoint `pg-optima`.
- Registrar routers en `src/pg_optima/config/api.py`; `/api/v1/docs` y `/api/v1/openapi.json` siguen devolviendo 200.
- Añadir `ping()` seguro a `PostgresSandboxExecutor` si no existe.
- Tests de contrato Gate 1: `tests/integration/test_api_audits.py`, `tests/integration/test_api_helpers.py`, `tests/integration/test_cli.py`. **Los escribe Gate 1.** El implementador no crea, edita ni debilita tests.

**Fuera de alcance:**
- Cambios de comportamiento en el orquestador, el sandbox o los contratos de `core/`.
- Autenticación, autorización, rate limiting, CORS o despliegue.
- Ejecución real contra APIs externas o bases de datos de producción.
- Frontend, frameworks agénticos, nuevas dependencias.
- `push`, `merge` o `COMMIT` en el sandbox.

## Decisiones congeladas

No se renegocian durante la implementación.

### A) `GET /api/v1/health`

Respuesta JSON exacta, sin campos adicionales:

```json
{
  "status": "ok",
  "app_db": "ok",
  "sandbox_db": "ok"
}
```

- `status`: `"ok"` solo si `app_db` y `sandbox_db` están ambos `"ok"`; en cualquier otro caso `"degraded"`.
- `app_db`: `"ok"` si `django.db.connection` ejecuta `SELECT 1`; `"error"` si lanza cualquier excepción de base de datos.
- `sandbox_db`: `"ok"` si `PostgresSandboxExecutor.ping()` devuelve `True`; `"error"` si devuelve `False` o lanza.
- Código HTTP: `200` si ambos `"ok"`; `503` si alguno falla.
- `ping()` usa el pool `sandbox_ro` con timeout corto, no lanza hacia el endpoint y no expone DSN, usuario, contraseña ni detalle de conexión.
- El endpoint nunca deja caer el proceso: captura excepciones y siempre devuelve JSON tipado.
- Los logs no incluyen DSN, credenciales ni la API key.

### B) `POST /api/v1/audits`

Body Pydantic estricto (`extra="forbid"`):

```json
{
  "sql": "SELECT ...",
  "max_iterations": 3,
  "allow_index_advisory": true,
  "max_cost_usd": "0.15"
}
```

- `sql`: string obligatorio, `strip()` no vacío, longitud máxima `10000`.
- `max_iterations`: entero `1..5`, default `3`.
- `allow_index_advisory`: bool, default `true`.
- `max_cost_usd`: `Decimal` opcional, estrictamente mayor que `0`.
- Cualquier campo extra, tipo incorrecto o valor fuera de rango -> `422` (validación de Django-Ninja/Pydantic). El handler no se ejecuta.
- Respuesta `200` con el resumen completo de `AuditResult` más `run_id`:

```json
{
  "run_id": "uuid",
  "status": "accepted",
  "route": "rewrite_only",
  "original_sql": "SELECT ...",
  "baseline_metrics": {},
  "best_candidate_sql": "...",
  "best_proposed_indexes": [],
  "best_metrics": {},
  "buffer_reduction_pct": 0.0,
  "time_reduction_pct": 0.0,
  "total_prompt_tokens": 0,
  "total_completion_tokens": 0,
  "estimated_cost_usd": "0",
  "total_latency_ms": 0,
  "error_message": "",
  "iterations": []
}
```

- SQL inválido o peligroso **no es 500**: el guard del orquestador produce un run `rejected` y la API responde `200`.
- Error de configuración del provider (API key ausente o modelo fuera de `PRICE_TABLE`) -> `503` con `{"detail": "<mensaje saneado>"}`; nunca se llama a la red antes de validar la configuración.
- Cualquier otro fallo no controlado no debe filtrar secretos; se traduce a `503` saneado.

### C) `GET /api/v1/audits/{run_id}`

- `run_id` se declara como `UUID`; un UUID inválido -> `422`.
- Si no existe -> `404` con body exacto `{"detail": "audit run not found"}`.
- Si existe -> `200` con el detalle completo del `AuditRun` y todas sus `AuditIteration`:

```json
{
  "run_id": "uuid",
  "original_sql": "...",
  "route": "rewrite_only",
  "status": "accepted",
  "baseline_metrics": {},
  "best_candidate_sql": "...",
  "best_proposed_indexes": [],
  "best_metrics": {},
  "buffer_reduction_pct": 0.0,
  "time_reduction_pct": 0.0,
  "total_prompt_tokens": 0,
  "total_completion_tokens": 0,
  "estimated_cost_usd": "0",
  "total_latency_ms": 0,
  "error_message": "",
  "created_at": "2026-12-10T00:00:00Z",
  "iterations": [
    {
      "iteration_number": 1,
      "candidate_sql": "...",
      "proposed_indexes": [],
      "explanation": "...",
      "equivalence_passed": true,
      "performance_passed": true,
      "failure_code": null,
      "feedback_detail": "",
      "candidate_metrics": {},
      "prompt_tokens": 0,
      "completion_tokens": 0,
      "latency_ms": 0,
      "created_at": "2026-12-10T00:00:00Z"
    }
  ]
}
```

- Las iteraciones se ordenan por `iteration_number` ascendente.

### D) `GET /api/v1/audits`

Query params:

- `limit`: entero `1..100`, default `20`.
- `offset`: entero `>= 0`, default `0`.
- `status`: opcional, validado contra `AuditStatus`.
- `route`: opcional, validado contra `RouteDecision`.

Respuesta `200`:

```json
{
  "items": [
    {
      "run_id": "uuid",
      "status": "rejected",
      "route": "rejected_unsafe",
      "original_sql": "...",
      "created_at": "2026-12-10T00:00:00Z",
      "estimated_cost_usd": "0"
    }
  ],
  "total": 2,
  "limit": 20,
  "offset": 0
}
```

- `total` es el conteo total después de aplicar filtros, antes de paginar.
- `items` se ordena por `created_at` descendente.
- `limit=0`, `limit=101`, `offset=-1`, `status` inventado o `route` inventada -> `422`.
- Los filtros se aplican de forma combinada.

### E) Registro de routers

- `config/api.py` registra los routers de health y audits bajo `/api/v1`.
- `/api/v1/docs` y `/api/v1/openapi.json` siguen devolviendo `200`.
- Las rutas se exponen exactamente como se especifica; no se añaden prefijos extra.

### F) Composición e inyección (`src/pg_optima/composition.py`)

```python
class ConfigError(RuntimeError): ...

def build_provider(settings: Settings) -> OpenAICompatibleProvider: ...
def build_executor(settings: Settings) -> PostgresSandboxExecutor: ...
def build_repository() -> DjangoAuditRepository: ...
def build_orchestrator(...) -> AuditOrchestrator: ...

@contextmanager
def orchestrator_scope() -> Iterator[AuditOrchestrator]: ...
@contextmanager
def executor_scope() -> Iterator[PostgresSandboxExecutor]: ...
```

- `build_provider` valida, **antes** de crear `OpenAICompatibleProvider` y sin red:
  - `settings.llm_api_key is not None`;
  - `llm_router_model`, `llm_diagnosis_model` y `llm_synthesis_model` existen en `PRICE_TABLE`.
- Si falla, lanza `ConfigError` con mensaje saneado. El mensaje puede nombrar la variable ausente o el modelo desconocido, pero nunca la API key, el DSN ni otro secreto.
- `build_executor(settings)` -> `PostgresSandboxExecutor(settings)`.
- `build_repository()` -> `DjangoAuditRepository()`.
- `build_orchestrator(...)` cablea provider, executor, repositorio y settings.
- `orchestrator_scope()` y `executor_scope()` son context managers que cierran únicamente los recursos que ellos mismos construyeron. Un objeto inyectado por factory es propiedad del caller y **no** se cierra desde la composición.
- Override de tests sin monkeypatch: se leen callables opcionales con
  `getattr(django.conf.settings, "PGOPTIMA_ORCHESTRATOR_FACTORY", None)` y
  `getattr(django.conf.settings, "PGOPTIMA_EXECUTOR_FACTORY", None)`.
  Si existen, se usan; si no, se construye desde `get_settings()`.
- Las factories son callables **sin argumentos**. `PGOPTIMA_EXECUTOR_FACTORY` devuelve un objeto con `ping()`; `PGOPTIMA_ORCHESTRATOR_FACTORY` devuelve un objeto con `run(sql, *, max_iterations=..., allow_index_advisory=..., max_cost_usd=...)`.
- Los tests inyectan con `django.test.override_settings` sobre esos nombres de setting.
- No se permite importar `composition` desde los tests de contrato: la superficie pública es HTTP/CLI más las factories.

### G) CLI (`src/pg_optima/cli/main.py`, Typer 0.29)

Se mantiene `version` y el entrypoint `pg-optima = "pg_optima.cli.main:app"`.

#### `pg-optima audit`

```bash
pg-optima audit --sql "SELECT ..." \
  [--max-iterations N] \
  [--allow-indexes/--no-allow-indexes] \
  [--max-cost-usd DECIMAL]
```

- Imprime en `stdout` un JSON legible con el resumen del run (mismos campos que `POST /api/v1/audits`).
- Exit `0` si el run se completa, con cualquier `status` (incluido `rejected`).
- Exit `1` si falla la configuración o la infraestructura; mensaje saneado en `stderr` (sin `sk-`, sin API key, sin DSN).
- No hay llamadas a red cuando se inyecta un orquestador fake.

#### `pg-optima inspect-schema`

```bash
pg-optima inspect-schema --tables orders,customers
```

- Parsea la lista separada por comas.
- Usa `sandbox_ro` a través de `PostgresSandboxExecutor.introspect_tables`.
- Imprime un JSON con el `SchemaSnapshot` (`{"tables": [...]}`).
- Exit `0` si funciona; exit `1` si falla el sandbox.

#### `pg-optima eval`

```bash
pg-optima eval --dataset PATH
```

- Lector JSON mínimo y tolerante a campos extra:
  - lista top-level de casos, o
  - dict con clave `cases` o `queries`.
- Cada caso exige `sql`; opcionales `id`, `expected_status`, `expected_route`.
- Ejecuta cada caso con el orquestador y resume:

```json
{"dataset": "path", "total": 2, "passed": 2, "failed": 0, "cases": []}
```

- `cases` contiene, como mínimo, `id`, `status`, `route` y `passed` por caso.
- Exit `0` si todos pasan; `1` si alguno falla; `2` si el dataset o la configuración es inválida (JSON inválido, estructura no reconocida, caso sin `sql`).
- Sin red con `FakeLLMProvider` inyectado.

#### `django.setup()`

Los comandos que persisten o construyen el orquestador ejecutan `django.setup()` de forma idempotente antes de tocar modelos o settings de Django.

### H) Tests Gate 1 (contrato)

Los tests no importan `pg_optima.composition`, `features.health` ni `features.audit_sql.api/schemas` en top-level. Usan solo módulos existentes y la superficie HTTP/CLI. La inyección se hace con `override_settings`.

- `tests/integration/test_api_audits.py`:
  - health `200` con sandbox real;
  - health `503` con executor fake que devuelve `False` o lanza;
  - POST con orquestador fake + sandbox real + `FakeLLMProvider` + `DjangoAuditRepository`, consulta verificada de self-join;
  - `DELETE FROM orders` -> `200`, `rejected`, `rejected_unsafe`, sin iteraciones;
  - validaciones `422` (sin SQL, SQL vacío, límites, coste, campo extra);
  - detalle `200` con iteraciones, `404` exacto y `422` para UUID inválido;
  - lista con `{items,total,limit,offset}`, paginación, filtros y `422`;
  - no filtración de `sk-test-secret`, `sandbox_ro`, `sandbox_ddl`, `postgresql://` ni la API key.
- `tests/integration/test_api_helpers.py`:
  - sin API key -> `POST` `503` saneado;
  - modelo desconocido -> `POST` `503` saneado, sin red (validación antes de HTTP).
- `tests/integration/test_cli.py`:
  - `inspect-schema` real;
  - `audit` con orquestador fake;
  - `audit` sin key -> exit `1` y `stderr` saneado;
  - `eval` con 2 casos -> exit `0` y resumen;
  - `eval` con expectativa incorrecta -> exit `1`;
  - dataset inválido -> exit `2` y el comando existe (no es un “No such command”).

## Tareas

- [ ] **T1 — health.** Añadir `PostgresSandboxExecutor.ping()` y `features/health/api.py` con el contrato de §A. Registrar el router.
- [ ] **T2 — schemas.** Crear `features/audit_sql/schemas.py` con request/response estrictos de §B–§D (`extra="forbid"` en el request).
- [ ] **T3 — composition.** Crear `composition.py` con `ConfigError`, builders, scopes y override por settings de §F.
- [ ] **T4 — API audits.** Crear `features/audit_sql/api.py` con POST, detalle y listado; mapear `ConfigError` a `503` saneado y errores de persistencia a `503` saneado. Registrar el router.
- [ ] **T5 — CLI.** Extender `cli/main.py` con `audit`, `inspect-schema` y `eval` de §G; mantener `version`.
- [ ] **T6 — Gate 1 RED.** Ejecutar los tres archivos de tests y verificar que fallan por comportamiento ausente, no por imports ni sintaxis. Corregir solo si un test pasa hoy o es tautológico.
- [ ] **T7 — Gate 2.** Ejecutar la compuerta completa y reportar PASS/REJECT con evidencia.

## Compuerta de verificación (Fase 4)

```bash
uv run pytest tests/integration/test_api_audits.py tests/integration/test_api_helpers.py tests/integration/test_cli.py -v
uv run pytest tests/ -v --cov=pg_optima --cov-fail-under=90
uv run python manage.py makemigrations --check --dry-run
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run prek run --all-files
uvx bandit -r src
```

Verificación adicional:
- `/api/v1/docs` y `/api/v1/openapi.json` siguen devolviendo `200`.
- Health devuelve `503` cuando el sandbox fake falla y `200` con el sandbox real.
- POST con `DELETE FROM orders` devuelve `200`, `rejected`, `rejected_unsafe` y cero iteraciones.
- Las respuestas y logs no contienen API key, `sandbox_ro`, `sandbox_ddl` ni `postgresql://`.
- `eval` usa `FakeLLMProvider`; no hay red real.
- Mutación: solo si la herramienta ya está instalada; no instalar nada. Si no existe, reportar `BLOCKED_MISSING_TOOL`.

## Riesgos

- El self-join de `orders` debe seguir produciendo `ACCEPTED` en el sandbox real; ya fue verificado en Fase 3 (`REWRITE_BASELINE_SQL` -> `REWRITE_CANDIDATE_SQL`). Si el planner cambia, el test de POST puede volverse `NO_IMPROVEMENT_FOUND`; no debilitar el contrato: ajustar la consulta verificada con evidencia real.
- `Decimal` en las respuestas JSON: Django-Ninja debe serializarlo de forma estable. El contrato acepta string o número, pero los tests solo comparan presencia y estado.
- Las factories inyectadas son propiedad del caller; si la API intenta cerrarlas, el fake de health puede fallar. El plan prohíbe cerrar objetos inyectados.
- La suite necesita `app_db` y `sandbox_db` arriba; si Docker no está disponible, reportar blocker con evidencia, no PASS.
