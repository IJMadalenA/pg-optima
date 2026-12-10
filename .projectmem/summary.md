# projectmem - eider

_Last updated: 2026-12-10_

## Project purpose
Replace this placeholder with a concise description of what this project does, who it serves, and the main technologies or runtime assumptions.

## Recent issues
- No issues logged yet.

## Decisions
- LLM access is OpenAI-compatible and fully env-driven (base URL, API key, router/diagnosis/synthesis model IDs). Tests and evals default to FakeLLMProvider; the real provider fails closed on unknown models in pricing.py. [src/pg_optima/infra/llm/]
- Phase-0 implementation conventions: project root doubles as Django root with manage.py and src/ layout; TRIVIAL_PASS uses Seq Scan actual_rows > 10000; API is synchronous; sandbox role grants live at the end of sandbox/init/03-seed.sql; structured logs use stdlib logging JSON (no structlog). [docs/03-implementation-plan.md]
- Fase 0: sandbox_db se aísla en la red Compose `sandbox_net`; app_db solo en `app_net` y app en ambas. Garantiza el requisito de 01-spec.md:137 (sandbox sin acceso de red a app_db) sin cambiar puertos ni servicios. [docker-compose.yml]
- Docker Compose isolates app_db (app_net) from sandbox_db (sandbox_net); sandbox_db has no network route to app_db, while app joins both networks. Enforces the spec's sandbox isolation requirement. [docker-compose.yml]

## Notes
- Initial commit
- ...
- New feature: feat: bootstrap pg-optima package with Django-ninja shell [manage.py]
- New feature: feat: seed deterministic e-commerce sandbox schema [sandbox/init/01-roles.sql]
- gotcha: el hook de OpenCode `tokless-rtk-v2` reescribe comandos shell (`uv run pytest` -> `uv run rtk pytest`, `uv run ruff check` -> `uv run rtk ruff check`). rtk 1.2.1 filtra salidas: con pytest en `-qq` (addopts -q + -q) imprime "Pytest: No tests collected" con EXIT=0 aunque 1 test pase.... [~/.config/opencode/plugins/tokless-rtk-v2.ts:18]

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

## Open questions
- None logged yet.
