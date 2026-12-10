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

## Notes
- gotcha: django-ninja with INSTALLED_APPS=["ninja"] serves local swagger.html; without django.contrib.staticfiles + STATIC_URL + staticfiles_urlpatterns (DEBUG), /api/v1/ninja/*.css|js return 404 and the viewer renders blank. docs 200 alone is not proof. [src/pg_optima/config/settings.py]
- gotcha: sandbox healthcheck counts orders, which is inserted before order_items/audit_events and before ANALYZE/GRANT; it can report healthy during the temporary init server. Before Phase 2, use a seed_complete marker created at the end of 03-seed.sql plus pg_isready -h 127.0.0.1. [docker-compose.yml:34]
- New feature: feat: implement core contracts, sql guard and plan analyzer [src/pg_optima/core/__init__.py]
- New feature: feat: implement evaluator rules, budget and prompts [src/pg_optima/core/budget.py]
- Merge: merge: phase 1 functional core
- gotcha: sql_guard depende de la forma del AST de sqlglot 30.40 (locks, INTO, concurrently, funciones schema-qualified). Al subir de versión mayor, repetir fuzz y los casos de bypass; no basta con que la suite pase. [src/pg_optima/core/sql_guard.py]
- New feature: feat: gate sandbox healthcheck on seed completion marker [sandbox/init/03-seed.sql]
- New feature: feat: add sandbox executor protocols and postgres adapter [src/pg_optima/infra/__init__.py]
- Merge: merge: phase 2 sandbox executor and equivalence oracle
- gotcha: Fase 2 quedó sin mutation score porque mutmut/cosmic-ray no están instalados y no se añaden dependencias; script/plan de mutación listo, ejecutar en worktree temporal cuando se autorice la herramienta. Cobertura infra 93 %. [docs/superpowers/plans/2026-12-10-phase-2-sandbox.md]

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
