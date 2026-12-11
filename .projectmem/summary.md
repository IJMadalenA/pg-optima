# projectmem - eider

_Last updated: 2026-12-11_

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
- ...2 earlier decisions not shown (`pjm search`, or `search_events(query)` via MCP)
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
- Fase 6: panel local con Django Admin + django-unfold 0.112.0 y páginas server-rendered que heredan admin/base_site.html. SystemSettings vive en DB solo para valores no secretos; la API key sigue en .env. Mermaid 12.4.1 vendorizado, sin CDN. [src/pg_optima/features/dashboard/]
- Fase 7: Unfold 0.112.0 no tiene `compressed_fields`; se omite. `list_filter_options` se declara como atributo de instancia en `__init__` (RUF012) en vez de atributo de clase. User/Group usan MRO `BaseUserAdmin, ModelAdmin` y forms de Unfold; no se añaden `unfold.contrib.*`. [src/pg_optima/features/audit_sql/admin.py]
- Identidad visual: paleta PostgreSQL (azul #336791/#0064A5/#008BB9, naranja #D24B03/#F26522, gris #585858) en Unfold y dashboard; logo Optima Orbit C + slogan `deterministic SQL audit`. El sidebar es gris en ambos temas, por eso SITE_LOGO light/dark usa logo-dark; login pinta logo-light con CSS... [src/pg_optima/config/settings.py]
- Cierre open-source: licencia MIT, CI en GitHub Actions con jobs quality (unit+estáticos+bandit) e integration (Compose + suite completa + eval fake), y release v0.1.0 con wheel/sdist. El job quality necesita un servicio PostgreSQL en 5433 porque tests/unit/test_dashboard_services.py usa app_db. [.github/workflows/ci.yml]
- Presentación pública: README bilingüe (ES principal, EN espejo), walkthrough GIF, SECURITY.md con reporte privado, Dependabot semanal. Dependabot ignora saltos major de Django porque v0.1.x soporta la línea 5.2 LTS; los patches siguen habilitados. [README.md]

## Notes
- New feature: feat: use unfold components in dashboard [src/pg_optima/features/dashboard/static/dashboard/app.css]
- Merge: merge: unfold admin refactor
- gotcha: `ruff format --check .` falla por 16 `.md` preexistentes de `.opencode/skills/django-unfold`; `ruff format --check src tests` está limpio. No formatear el skill vendorizado. Fase 7 no tiene mutation score: mutmut/cosmic-ray ausentes. [docs/superpowers/plans/2026-12-11-admin-unfold-refactor.md]
- New feature: feat: add optima orbit brand assets [src/pg_optima/features/dashboard/static/brand/admin.css]
- New feature: feat: apply postgresql palette to unfold [src/pg_optima/config/settings.py]
- New feature: feat: apply brand tokens to dashboard [src/pg_optima/features/dashboard/static/dashboard/app.css]
- Merge: merge: postgresql brand and optima orbit
- gotcha: `docs/assets/brand/social-preview.png` (1280x640) está listo, pero GitHub no permite subir Social Preview por API; hay que hacerlo desde Settings > Social preview. El resto de la marca (admin, dashboard, favicon, README) es server-side y no depende de CDN. [docs/assets/brand/social-preview.png]
- Merge: merge: add license and CI
- Repositorio publicado: social preview custom subido, repo fijado en el perfil, private vulnerability reporting y vulnerability alerts activados. CI de main verde; release v0.1.0 incluye wheel, sdist, social preview y walkthrough GIF. [.github/workflows/ci.yml]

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
