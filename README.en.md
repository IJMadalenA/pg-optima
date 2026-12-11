# pg-optima

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/logo-dark.svg">
    <img src="docs/assets/brand/logo-light.svg" alt="pg-optima — deterministic SQL audit" width="360">
  </picture>
</p>

<p align="center"><strong>deterministic SQL audit</strong> · PostgreSQL · Django · Unfold</p>

<p align="center">
  <strong>English</strong> · <a href="README.md">Español</a>
</p>

<p align="center">
  <a href="https://github.com/IJMAdalenA/pg-optima/actions/workflows/ci.yml"><img src="https://github.com/IJMAdalenA/pg-optima/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

`pg-optima` is a deterministic SQL audit and optimization engine for PostgreSQL.
It takes a read-only query, classifies its complexity, reads real catalog metadata,
and proposes rewrites or indexes. A proposal is accepted only when it proves
**exact semantic equivalence** and a **measured cost reduction** with
`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` inside an isolated instance.

The problem is twofold: teams receive slow queries without a verifiable diagnosis,
and purely generative tools cannot guarantee that the resulting SQL returns the
same rows. `pg-optima` separates deterministic judgment (AST, sandbox, oracle)
from LLM-assisted generation.

<p align="center">
  <img src="docs/assets/walkthrough/pg-optima-walkthrough.gif" alt="Walkthrough of the dashboard and an audit run" width="100%">
</p>

## Status

- **647 tests** and **93.68%** coverage.
- **18/18** evaluation cases; `route_accuracy` and `status_accuracy` at 100%.
- Median reduction: **−66.47% buffers**, **−66.92% time** (hardware-dependent).
- `ruff`, `format`, `ty`, `prek`, and `bandit` clean; no SAST findings.
- Reproducible dataset, report, and runner without an API key: `--provider fake`.
- Local server-rendered dashboard: no SPA, no CDN, no telemetry.

## What it includes

- **Fail-closed SQL gate:** `sqlglot` rejects multiple statements, DML/DDL, `COPY`,
  transactions, locks, `SELECT INTO`, dangerous functions, and NUL bytes before
  spending tokens.
- **Isolated PostgreSQL sandbox:** `sandbox_db` on its own network, `sandbox_ro` and
  `sandbox_ddl` roles, timeouts, and mandatory `ROLLBACK` for temporary indexes.
- **Exact equivalence:** bidirectional `EXCEPT ALL` plus positional verification with
  `ROW_NUMBER` when `ORDER BY` is present; `LIMIT` without deterministic order is
  flagged and never accepted on row count alone.
- **Bounded LLM loop:** router, diagnosis, and synthesis with strict Pydantic
  contracts, an OpenAI-compatible provider, a deterministic `FakeLLMProvider`, and
  a 16,000-token / 0.15 USD budget per run.
- **API and CLI:** Django-Ninja for `health`, `audits`, docs, and OpenAPI; Typer for
  `audit`, `inspect-schema`, `eval`, and `version`.
- **Operations panel:** Django Admin + Unfold, a dashboard of runs, persisted errors,
  a local Mermaid schema/ERD, non-secret settings in `app_db`, and the API key only
  in the environment.
- **Evaluations:** 18 versioned cases covering security, trivial queries, rewrites,
  indexes, and traps; aggregate metrics in `evals/report.json`.

## Identity

The identity starts from the PostgreSQL palette and the **Optima Orbit** symbol: a
blue orbit with an orange core. The wordmark is `pg-optima`; the slogan is
**deterministic SQL audit**.

| Role | Color |
| :--- | :--- |
| Primary blue | `#336791` |
| Dark blue | `#0064A5` |
| Light blue | `#008BB9` |
| Structural gray | `#585858` |
| Focus orange | `#D24B03` / `#F26522` |

Blue carries navigation and actions; orange is reserved for brand and focus.
Status badges keep green/amber/red so semantics are not confused with identity. SVG
assets live in [`docs/assets/brand/`](docs/assets/brand/) and
[`src/pg_optima/features/dashboard/static/brand/`](src/pg_optima/features/dashboard/static/brand/);
they are served locally, without a CDN or external fonts. The social preview image
is in [`docs/assets/brand/social-preview.png`](docs/assets/brand/social-preview.png).

## Local dashboard

The panel lives at `/dashboard/` and uses Django Admin + Unfold for authentication
and configuration. It shows runs, findings, persisted errors, metrics, and the schema
with a Mermaid ERD; non-secret configuration is stored in `app_db`. The API key is
read only from the environment.

![pg-optima dashboard](docs/assets/screenshots/dashboard.png)

```bash
uv run python manage.py createsuperuser
```

The screenshots use local sample data; credentials and database volumes are not
versioned.

| Findings | Run detail |
| :---: | :---: |
| ![Findings](docs/assets/screenshots/runs.png) | ![Run detail](docs/assets/screenshots/run-detail.png) |
| **Errors** | **Schema** |
| ![Errors](docs/assets/screenshots/errors.png) | ![Schema](docs/assets/screenshots/schema.png) |
| **Settings** | **Admin** |
| ![Settings](docs/assets/screenshots/settings.png) | ![Admin](docs/assets/screenshots/admin.png) |

The Unfold refactor unifies the shell: `SystemSettings`, `User`, and `Group` use
Unfold classes; audit views are read-only with status/route labels and horizontal
filters; the dashboard uses official components (`container`, `card`, `text`,
`title`, `table`, and `chart/line`). See
[`docs/adr/004-local-admin-dashboard.md`](docs/adr/004-local-admin-dashboard.md) and
the [brand spec](docs/superpowers/specs/2026-12-11-brand-postgresql-palette-design.md).

## Architecture

```mermaid
flowchart LR
    CLI["CLI (Typer)"] --> COMP["Composition"]
    API["API (Django-Ninja)"] --> COMP
    ADMIN["Admin + Unfold"] --> DASH["Server-rendered dashboard"]
    DASH --> REPO["Persistence"]
    DASH --> SB[("sandbox_db\nisolated PostgreSQL")]
    COMP --> ORQ["Orchestrator"]
    ORQ --> CORE["Pure core\n(sqlglot, plan, budget)"]
    ORQ --> LLM["LLM provider\nopenai | fake"]
    ORQ --> SB
    ORQ --> REPO
    REPO --> APP[("app_db\nPostgreSQL")]
```

The core (`src/pg_optima/core/`) is pure and I/O-free. The imperative layer injects
adapters for the LLM, sandbox, and repository. The CLI and API share the same use
cases. The panel reads the same repository and the same sandbox catalog.

## Quick start

Requirements: `uv`, Docker, and Compose.

```bash
cp .env.example .env
uv sync
docker compose up -d --wait
uv run python manage.py createsuperuser
```

The first start builds the image, starts `app_db`, `sandbox_db`, and the API, and
waits for the deterministic seed. Open `http://127.0.0.1:8000/admin/login/`;
`/` redirects to `/dashboard/`.

After changing `src/` or dependencies:

```bash
docker compose up -d --build app
```

Equivalence is exact even when the query has a `LIMIT`: a candidate is never
accepted merely because the row count matches. If an old `sandbox_db` is missing the
expected roles or seed, recreate it with `docker compose down -v && docker compose
up -d --wait` (this deletes both volumes and reseeds the data).

## API and CLI

| Surface | Use |
| :--- | :--- |
| `GET /api/v1/health` | Status of `app_db` and `sandbox_db`. |
| `POST /api/v1/audits` | Start an audit (`sql`, `max_iterations`, `allow_index_advisory`, `max_cost_usd`). |
| `GET /api/v1/audits` | Paginated list with status, route, and date filters. |
| `GET /api/v1/audits/{run_id}` | Detail with iterations, metrics, and candidate. |
| `/api/v1/docs` · `/api/v1/openapi.json` | Local Swagger UI and OpenAPI contract. |

```bash
uv run pg-optima inspect-schema --tables orders
uv run pg-optima eval --dataset evals/dataset/benchmark_queries.json --provider fake
uv run pg-optima audit --sql "SELECT * FROM orders WHERE customer_id = 42"
```

`audit` uses the real provider and requires `PGOPTIMA_LLM_API_KEY`;
`inspect-schema` and `eval --provider fake` work without a key and without external
network access.

## Evaluations

Results from `--provider fake` on the versioned corpus. Values are copied from
[`evals/report.json`](evals/report.json), generated by the runner across three
consecutive runs that are stable in the deterministic fields.

| Metric | Value |
| :--- | ---: |
| Cases executed | 18 |
| Cases passed | 18/18 |
| Failed | 0 |
| `route_accuracy` | 100.00% |
| `status_accuracy` | 100.00% |
| Semantic equivalence (accepted + partial) | 100.00% |
| Optimization success (10 optimizable) | 100.00% |
| Median buffer reduction | 66.47% |
| Median time reduction | 66.92% |
| Mean iterations | 0.89 |
| Total / mean tokens | 6400 / 355.56 |
| Prompt / completion tokens | 4800 / 1600 |
| Estimated cost | 0.0048 USD |
| `accepted` / `partial_improvement` | 10 / 0 |
| `no_improvement_found` / `rejected` / `trivial_pass` | 2 / 3 / 3 |

Time reduction is indicative: `EXPLAIN ANALYZE` depends on cache and hardware. The
66.92% figure is the value stored in `evals/report.json`; real runs have shown a
median range of roughly 66.7%–69.4%. Buffer medians and the other deterministic
fields did not change.

## Security and limits

The reporting policy and deployment model are in [`SECURITY.md`](SECURITY.md). Do not
expose this stack to an untrusted network.

- **Isolated sandbox:** queries run in `sandbox_db`, separate from `app_db` and with
  no access to production.
- **Unprivileged roles:** `sandbox_ro` can only read; `sandbox_ddl` can create
  temporary indexes but is not a superuser and cannot read server files.
- **Forced rollback:** every benchmark index is created inside a transaction and
  rolled back in `finally`. `COMMIT` is never executed; `CONCURRENTLY` is rejected.
- **Network-free fake path:** `--provider fake` does not read API keys, build HTTP
  clients, or require external network access.
- **Limits:** 16,000-token and 0.15 USD budget per run, 90 s global timeout, 5 s
  `statement_timeout` for reads and 10 s for index creation.
- **Suite scope:** 18 SQL cases; the fake provider measures the engine and corpus
  calibration, **not** real LLM quality. Timings vary by hardware.

### Accepted local scope

| Risk | Acceptance |
| :--- | :--- |
| C1: no API authentication or rate limiting | Local/loopback only |
| C2: loopback without TLS | Local/loopback only |
| C3: raw `feedback_detail` sent to the LLM | Local/loopback only |
| C8: no production error hardening | Local/loopback only |

Do not expose the API or use real data without authentication, TLS, and sanitized
errors. The panel and API are intended for a single local operator.

## Verification

```bash
uv run pg-optima eval --dataset evals/dataset/benchmark_queries.json --provider fake
uv run pytest --cov=pg_optima --cov-fail-under=90
uv run ruff check .
uv run ruff format --check src tests
uv run ty check
uv run prek run --all-files
uvx bandit -r src
uv run python manage.py makemigrations --check --dry-run
```

## Documentation

- [Functional and technical specification](docs/01-spec.md)
- [Architecture](docs/02-architecture.md)
- [Implementation plan](docs/03-implementation-plan.md)
- [Decisions (ADR)](docs/04-decisions.md)
- [Security policy](SECURITY.md)
- [ADR 001: fail-closed SQL gate](docs/adr/001-sql-guard-fail-closed.md)
- [ADR 002: exact equivalence and rollback](docs/adr/002-exact-equivalence-and-rollback.md)
- [ADR 003: deterministic fake provider and budget](docs/adr/003-deterministic-fake-provider-budget.md)
- [ADR 004: local admin dashboard](docs/adr/004-local-admin-dashboard.md)
- [PostgreSQL brand + Optima Orbit design](docs/superpowers/specs/2026-12-11-brand-postgresql-palette-design.md)

## License

Distributed under the MIT License. See [`LICENSE`](LICENSE).
