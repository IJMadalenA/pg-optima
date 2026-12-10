# projectmem - eider

_Last updated: 2026-12-10_

## Project purpose
`pg-optima` is a deterministic, read-only SQL audit and optimization engine for
PostgreSQL. It rejects unsafe SQL before any LLM call, measures real plans with
`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`, and accepts an optimization only when
it is semantically equivalent and measurably faster. Stack: Python 3.13, Django
5.2 + django-ninja, PostgreSQL 17, psycopg 3, sqlglot, Pydantic v2, uv, Docker
Compose.

## Recent issues
- [DONE] #0001 Pending: harden local stack (loopback ports, non-root app, django-ninja docs, README security) [docker-compose.yml] (fixed)

## Decisions
- LLM access is OpenAI-compatible and fully env-driven (base URL, API key, router/diagnosis/synthesis model IDs). Tests and evals default to FakeLLMProvider; the real provider fails closed on unknown models in pricing.py. [src/pg_optima/infra/llm/]
- Phase-0 implementation conventions: project root doubles as Django root with manage.py and src/ layout; TRIVIAL_PASS uses Seq Scan actual_rows > 10000; API is synchronous; sandbox role grants live at the end of sandbox/init/03-seed.sql; structured logs use stdlib logging JSON (no structlog). [docs/03-implementation-plan.md]
- Fase 0: sandbox_db se aísla en la red Compose `sandbox_net`; app_db solo en `app_net` y app en ambas. Garantiza el requisito de 01-spec.md:137 (sandbox sin acceso de red a app_db) sin cambiar puertos ni servicios. [docker-compose.yml]
- Docker Compose isolates app_db (app_net) from sandbox_db (sandbox_net); sandbox_db has no network route to app_db, while app joins both networks. Enforces the spec's sandbox isolation requirement. [docker-compose.yml]
- Static docs assets: register django.contrib.staticfiles.views.serve unconditionally at ^static/(?P<path>.*)$ instead of staticfiles_urlpatterns(), because pytest-django forces DEBUG=False at import and django.conf.urls.static.static() then returns [] (route absent; @override_settings(DEBUG=True)... [src/pg_optima/config/urls.py:6]
- Phase 0 contracts: GuardResult is shared by SQL and index validation; RouterClassification.route is limited to REWRITE_ONLY/INDEX_ADVISORY; AuditStatus includes UNRECOVERABLE_ERROR; max_equivalence_rows defaults to 100000 and is configurable. [docs/04-decisions.md]
- Fase 1: la mediana de PlanMetrics es componente a componente (tiempo, buffers, filas); la selección de mejor parcial descarta candidatos con más buffers que la línea base o tiempo >5% peor, y conserva cualquier mejora positiva. [src/pg_optima/core/evaluator_rules.py]
- Fase 2: PostgresSandboxExecutor valida sintaxis de una sola sentencia y rechaza control transaccional por sí mismo, pero la política SELECT-only y funciones prohibidas sigue siendo responsabilidad de sql_guard upstream; Fase 3 debe cablearlo antes de cualquier llamada al executor. [src/pg_optima/infra/postgres/sandbox.py]
- Fase 3: LLMProvider expone last_usage como LLMUsage (prompt/completion tokens, latencia, coste Decimal); el orquestador acumula uso exacto por llamada y falla cerrado si falta. Candidata idéntica al SQL original no se marca PARTIAL_IMPROVEMENT. [src/pg_optima/infra/protocols.py]
- Fase 4: NUL en SQL se rechaza dos veces por defensa en profundidad: schema HTTP devuelve 422 sin invocar el orquestador y validate_input_sql devuelve syntax_error (CLI termina con run REJECTED). [src/pg_optima/core/sql_guard.py]
- Fase 5: el runner de evals usa FakeLLMProvider y mide el motor determinista + corpus, no la calidad de un LLM real; el proveedor OpenAI no se ejecutó. Las medianas de tiempo son ruidosas por hardware; buffers y el resto de campos deterministas son la referencia estable. [src/pg_optima/evals/runner.py]
- Auditoría final de calidad y seguridad: PASS solo para local/loopback/sandbox sintético sobre 43b713a. C4/C5/C7 cerrados; C1 (sin auth/rate limit), C2 (DEBUG true), C3 (feedback crudo) y C8 (hardening/CI) quedan aceptados y documentados. No exponer la API ni usar datos reales sin corregirlos. [docs/adr/002-exact-equivalence-and-rollback.md]

## Notes
- New feature: feat: expose phase 4 audit API and CLI [src/pg_optima/cli/main.py]
- Merge: merge: phase 4 audit API and CLI
- gotcha: el contenedor app no monta el código; tras cambiar src/ hay que reconstruir con `docker compose up -d --build app` antes de probar HTTP. Un contenedor viejo puede devolver 404 en /api/v1/health aunque los tests pasen. [docker-compose.yml]
- New feature: feat: add phase 5 evaluation suite [evals/runner.py]
- Merge: merge: phase 5 evals and documentation
- gotcha: `pg-optima eval --provider fake` no lee PGOPTIMA_LLM_API_KEY ni crea clientes HTTP, pero sí escribe AuditRun/AuditIteration en app_db y ejecuta EXPLAIN real en sandbox_db; no es un test puro en memoria. Los índices de benchmark se revierten. [src/pg_optima/evals/runner.py]
- New feature: feat(logging): configure pg_optima stream logger [src/pg_optima/config/settings.py]
- New feature: feat(guard): add schema-qualified table identity and extend denylist [src/pg_optima/core/contracts.py]
- Merge: merge: close security and quality audit findings
- gotcha: deuda post-auditoría en 43b713a: timeout DDL de 5 s en measure_explain con índice (debería 10 s), equivalencia no trivial con `; -- comentario`, check_equivalence sin reset de sesión, TableRef.schema warning y funciones SECURITY DEFINER/extensiones de una BD real sin validar (R8).... [src/pg_optima/infra/postgres/sandbox.py]

## Key files
- `pricing.py`
- `manage.py`
- `sandbox/init/03-seed.sql`
- `.python-version`
- `pyproject.toml`
- `src/pg_optima/__init__.py`
- `src/pg_optima/cli/__init__.py`
- `src/pg_optima/cli/main.py`
- `src/pg_optima/config/__init__.py`
- `src/pg_optima/config/api.py`
- `src/pg_optima/config/asgi.py`
- `src/pg_optima/config/env.py`
- `sandbox/init/01-roles.sql`
- `sandbox/init/02-schema.sql`
- `1.2.1`
- `01-spec.md:137`
- `src/pg_optima/config/settings.py`
- `Dockerfile`
- `README.md`
- `docker-compose.yml`

## Open questions
- None logged yet.
