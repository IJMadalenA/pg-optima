# eider — plan

> Editable **intent** file: ideas + plans — what we *mean to do*.
> This is NOT the event log. `events.jsonl` -> `summary.md` records what
> *happened*; this file records what we *intend*. The AI reads it at
> session start and edits it directly (like `PROJECT_MAP.md`): add ideas
> and plans, check items off, move done work down to Shipped. Plans are
> never logged as events.

## Ideas
_Loose thoughts, not yet committed to._

## Active plans
_What we're working toward now. Use `- [ ]` / `- [x]` checklists._

- [x] Fase 0 — bootstrap, Docker Compose, seed determinista (`docs/superpowers/plans/2026-12-10-phase-0-bootstrap.md`)
- [x] Fase 1 — Functional Core puro (`docs/superpowers/plans/2026-12-10-phase-1-functional-core.md`)
- [x] Fase 2 — Sandbox Executor y oráculo de equivalencia (`docs/superpowers/plans/2026-12-10-phase-2-sandbox.md`)
- [x] Fase 3 — Capa LLM y orquestador (`docs/superpowers/plans/2026-12-10-phase-3-orchestrator.md`)
- [x] Fase 4 — API Django-Ninja y CLI (`docs/superpowers/plans/2026-12-10-phase-4-api-cli.md`)
- [x] Fase 5 — Evals y documentación (`docs/superpowers/plans/2026-12-10-phase-5-evals-docs.md`)
- [x] Fase 6 — Admin local con Unfold (`docs/superpowers/plans/2026-12-11-admin-dashboard.md`)
- [x] Fase 7 — Refactor admin con django-unfold (`docs/superpowers/plans/2026-12-11-admin-unfold-refactor.md`)

## Next
_Queued, but not started._

- [x] Phase 2 prerequisite: sandbox healthcheck must use a `seed_complete` marker created at the end of `03-seed.sql` plus `pg_isready -h 127.0.0.1`. Counting `orders` can report healthy during the temporary init server.
- [ ] Harden `tests/smoke/test_bootstrap.py` default assertion so a `PGOPTIMA_*` environment override cannot make it fail (assert `model_fields[...] .default`, not an instantiated `Settings`).

## Someday / maybe

## Shipped
_Move completed plans here so the top stays about the future._

- Fase 1 — Functional Core puro: 253 tests, cobertura 99.11 %, mutación 92.31 %, bandit 0, fuzz 0 fallos. Merge `7a9862e`.
- Fase 2 — Sandbox Executor y equivalencia: 289 tests, cobertura infra 93 %, bandit 0, aislamiento y rollback verificados; mutación bloqueada por herramienta ausente. Merge `e8a4442`.
- Fase 3 — LLM y orquestador: 357 tests, cobertura 95.29 %, e2e de 7 escenarios, presupuesto exacto y rollback de índices. Merge `cdb0fff`.
- Fase 4 — API y CLI: 390 tests, cobertura 93.97 %, health/docs/openapi 200, NUL rechazado 422, fuzz HTTP sin 500. Merge `f631e46`.
- Fase 5 — Evals y documentación: 18/18 casos, 408 tests, cobertura 92.61 %, 3 ADRs y README profesional; mutación no ejecutada. Merge `3154ada`.
- Fase 6 — Admin local con Unfold: 624 tests, cobertura 93.56 %, 6 páginas staff 200, Unfold/Mermaid locales, settings DB aplicados al siguiente run, sin fugas de secretos. Merge `54863a1`.
- Fase 7 — Refactor admin Unfold: 636 tests, cobertura 93.68 %, SystemSettings/User/Group con Unfold, `@display` y filtros en auditoría, componentes Unfold en dashboard, capturas actualizadas. Mutación bloqueada por herramienta ausente. Merge `3709941`.
- Identidad PostgreSQL + Optima Orbit: 647 tests, cobertura 93.68 %, paleta Unfold/dashboard, logo y favicon SVG, sidebar `#585858`, focus naranja, capturas y social preview. Merge `f67316a`.
- Cierre OSS: LICENSE MIT, CI GitHub Actions (quality + integration), release `v0.1.0` con wheel, sdist y social preview. Commit `03887cf` (CI verde); release publicado.
- Auditoría final calidad/seguridad: PASS local sobre `43b713a`; 513 tests, cobertura 92.53 %, C4/C5/C7 cerrados, C1/C2/C3/C8 aceptados solo local/loopback, deuda menor documentada. Merge `41e9407`.
