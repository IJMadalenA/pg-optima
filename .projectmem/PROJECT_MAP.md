# Project Map - eider

## Project purpose

`pg-optima` is a deterministic, read-only SQL audit and optimization engine for
PostgreSQL. It rejects unsafe SQL before any LLM call, measures real plans with
`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`, and accepts an optimization only when
it is semantically equivalent and measurably faster. Stack: Python 3.13, Django
5.2 + django-ninja, PostgreSQL 17, psycopg 3, sqlglot, Pydantic v2, uv, Docker
Compose.

## Structure

- `src/pg_optima/core/` — pure deterministic logic: contracts, SQL guard, plan
  analyzer, evaluator rules, budget, prompts. No I/O.
- `src/pg_optima/infra/` — adapters: PostgreSQL sandbox executor, LLM provider,
  audit repository.
- `src/pg_optima/features/audit_sql/` — orchestration, Django models and service.
- `src/pg_optima/config/` — Pydantic settings, Django settings/URLs/ASGI.
- `src/pg_optima/cli/` — Typer CLI (`pg-optima`).
- `sandbox/init/` — roles, schema and deterministic seed for `sandbox_db`.
- `tests/smoke/`, `tests/integration/` — local stack and seed invariants.
- `docs/` — spec, architecture, phase plan and ADRs.

## Relationships

`cli`/HTTP API call `features.audit_sql.AuditOrchestrator`, which composes pure
`core` rules with `infra` adapters. `app_db` stores runs/iterations through the
Django ORM; `sandbox_db` is the isolated read/DDL execution target. The LLM
provider is env-driven and replaced by `FakeLLMProvider` in tests and evals.

## Key files

- `docs/01-spec.md` — functional requirements and DoD.
- `docs/02-architecture.md` — contracts, state machine and persistence.
- `docs/03-implementation-plan.md` — phase-by-phase implementation plan.
- `docs/04-decisions.md` — accepted ADRs.
- `docker-compose.yml` — loopback-only local stack with isolated networks.
- `.projectmem/plan.md` — current phase checklist and deferred prerequisites.
