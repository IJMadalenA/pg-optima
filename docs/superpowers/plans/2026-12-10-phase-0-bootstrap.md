# Fase 0 — Bootstrap, Docker y Seed: Plan de Implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dejar el repositorio reproducible: paquete `pg-optima` instalable, Django-Ninja arrancando, Docker Compose con `app_db`/`sandbox_db`/`app`, y `sandbox_db` sembrada con 1.15M filas deterministas.

**Architecture:** Layout `src/` con Django como shell de la API. `sandbox/init/*.sql` corre una sola vez al crear el volumen; las tablas se crean como `sandbox_ddl` para permitir `CREATE INDEX` transaccional y se concede `SELECT` a `sandbox_ro`.

**Tech Stack:** Python 3.13, uv, Django 5.2, django-ninja, PostgreSQL 17, Docker Compose, ruff, ty, prek, pytest.

**Fuente de verdad:** `docs/01-spec.md`, `docs/02-architecture.md`, `docs/03-implementation-plan.md`.

**Desviación consciente:** el archivo de prek se llama `prek.toml` (nombre que el CLI descubre); `docs/02-architecture.md` lo lista como `.prek.toml`, que prek no lee por defecto.

---

### Task 1: Paquete Python, Django mínimo y CLI stub

**Files:**

- Create: `pyproject.toml`
- Create: `.python-version`
- Create: `manage.py`
- Create: `src/pg_optima/__init__.py`
- Create: `src/pg_optima/config/__init__.py`
- Create: `src/pg_optima/config/env.py`
- Create: `src/pg_optima/config/api.py`
- Create: `src/pg_optima/config/urls.py`
- Create: `src/pg_optima/config/asgi.py`
- Create: `src/pg_optima/config/settings.py`
- Create: `src/pg_optima/cli/__init__.py`
- Create: `src/pg_optima/cli/main.py`
- Create: `tests/smoke/test_bootstrap.py`

- [ ] **Step 1: Escribir el smoke test**

```python
from pg_optima.config.env import Settings


def test_budget_defaults_match_spec() -> None:
    assert Settings.model_fields["max_tokens_per_run"].default == 16000
    assert str(Settings.model_fields["max_cost_usd"].default) == "0.15"
```

- [ ] **Step 2: Ejecutarlo para verlo fallar**

Run: `uv run pytest tests/smoke -q`
Expected: FAIL con `ModuleNotFoundError: No module named 'pg_optima'` (aún no existe `pyproject.toml`).

- [ ] **Step 3: Crear `pyproject.toml`**

```toml
[project]
name = "pg-optima"
version = "0.1.0"
description = "Deterministic SQL audit and optimization engine for PostgreSQL"
requires-python = ">=3.13"
dependencies = [
    "django>=5.2,<6.0",
    "django-ninja>=1.4",
    "httpx>=0.28",
    "psycopg[binary,pool]>=3.2",
    "pydantic>=2.11",
    "pydantic-settings>=2.7",
    "sqlglot>=26.0",
    "typer>=0.15",
    "uvicorn>=0.34",
]

[dependency-groups]
dev = [
    "prek",
    "pytest>=8.3",
    "pytest-cov>=6.0",
    "pytest-django>=4.9",
    "ruff>=0.11",
    "ty",
]

[project.scripts]
pg-optima = "pg_optima.cli.main:app"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/pg_optima"]

[tool.uv]
package = true

[tool.ruff]
line-length = 100
target-version = "py313"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "SIM", "RUF"]

[tool.pytest.ini_options]
DJANGO_SETTINGS_MODULE = "pg_optima.config.settings"
pythonpath = ["src"]
testpaths = ["tests"]
addopts = "-q"

[tool.coverage.run]
source = ["pg_optima"]
```

- [ ] **Step 4: Crear `.python-version`**

```text
3.13
```

- [ ] **Step 5: Crear `manage.py`**

```python
#!/usr/bin/env python
import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pg_optima.config.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
```

- [ ] **Step 6: Crear `src/pg_optima/config/env.py`**

```python
from decimal import Decimal
from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PGOPTIMA_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    django_secret_key: SecretStr = SecretStr("dev-only-insecure-key")
    debug: bool = True
    allowed_hosts: list[str] = ["*"]

    app_db_name: str = "pgoptima"
    app_db_user: str = "pgoptima"
    app_db_password: SecretStr = SecretStr("pgoptima")
    app_db_host: str = "localhost"
    app_db_port: int = 5433

    sandbox_ro_dsn: str = "postgresql://sandbox_ro:sandbox_ro@localhost:5434/sandbox"
    sandbox_ddl_dsn: str = "postgresql://sandbox_ddl:sandbox_ddl@localhost:5434/sandbox"
    sandbox_statement_timeout_ms: int = 5000
    sandbox_index_timeout_ms: int = 10000

    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: SecretStr | None = None
    llm_router_model: str = "gpt-4o-mini"
    llm_diagnosis_model: str = "gpt-4o-mini"
    llm_synthesis_model: str = "gpt-4o-mini"
    llm_timeout_s: float = 30.0

    max_tokens_per_run: int = 16000
    max_cost_usd: Decimal = Decimal("0.15")
    run_timeout_s: int = 90


@lru_cache
def get_settings() -> Settings:
    return Settings()
```

- [ ] **Step 7: Crear `src/pg_optima/config/settings.py`**

```python
from pg_optima.config.env import get_settings

config = get_settings()

SECRET_KEY = config.django_secret_key.get_secret_value()
DEBUG = config.debug
ALLOWED_HOSTS = config.allowed_hosts

INSTALLED_APPS: list[str] = []
MIDDLEWARE: list[str] = []
ROOT_URLCONF = "pg_optima.config.urls"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config.app_db_name,
        "USER": config.app_db_user,
        "PASSWORD": config.app_db_password.get_secret_value(),
        "HOST": config.app_db_host,
        "PORT": config.app_db_port,
    }
}

USE_TZ = True
TIME_ZONE = "UTC"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
```

- [ ] **Step 8: Crear `src/pg_optima/config/api.py`, `urls.py` y `asgi.py`**

`api.py`:

```python
from ninja import NinjaAPI

api = NinjaAPI(title="pg-optima", version="0.1.0")
```

`urls.py`:

```python
from django.urls import path

from pg_optima.config.api import api

urlpatterns = [path("api/v1/", api.urls)]
```

`asgi.py`:

```python
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pg_optima.config.settings")

application = get_asgi_application()
```

- [ ] **Step 9: Crear `src/pg_optima/cli/main.py` y los `__init__.py`**

`cli/main.py`:

```python
import typer

app = typer.Typer(no_args_is_help=True)


@app.command()
def version() -> None:
    """Print the CLI version."""
    typer.echo("pg-optima 0.1.0")
```

`src/pg_optima/__init__.py`, `src/pg_optima/config/__init__.py` y `src/pg_optima/cli/__init__.py` quedan vacíos. `tests/smoke/__init__.py` no se crea.

- [ ] **Step 10: Sincronizar dependencias**

Run: `uv sync`
Expected: crea `.venv/` y `uv.lock` sin errores.

- [ ] **Step 11: Verificar test, Django y CLI**

Run: `uv run pytest tests/smoke -q`
Expected: `1 passed`.

Run: `uv run python manage.py check`
Expected: `System check identified no issues (0 silenced).`

Run: `uv run pg-optima version`
Expected: `pg-optima 0.1.0`.

- [ ] **Step 12: Verificar lint y tipos**

Run: `uv run ruff check .`
Expected: `All checks passed!`

Run: `uv run ty check`
Expected: exit code 0. Si ty reporta errores por Django sin stubs, corregir el código con `# type: ignore[...]` justificado o ajustar `[tool.ty]`; no silenciar en masa.

- [ ] **Step 13: Commit**

```bash
git add pyproject.toml uv.lock .python-version manage.py src tests/smoke
git commit -m "feat: bootstrap pg-optima package with Django-ninja shell"
```

---

### Task 2: Docker Compose, Dockerfile y entorno

**Files:**

- Create: `Dockerfile`
- Create: `.dockerignore`
- Create: `docker-compose.yml`
- Create: `.env.example`
- Modify: `.gitignore`

- [ ] **Step 1: Crear `Dockerfile`**

```dockerfile
FROM ghcr.io/astral-sh/uv:0.11.31 AS uv

FROM python:3.13-slim

COPY --from=uv /uv /uvx /bin/

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000

CMD ["uvicorn", "pg_optima.config.asgi:application", "--host", "0.0.0.0", "--port", "8000"]
```

- [ ] **Step 2: Crear `.dockerignore`**

```text
.git
.venv
__pycache__
*.pyc
.pytest_cache
.ruff_cache
.coverage
htmlcov
.env
.codegraph
.projectmem
docs
evals/reports
```

- [ ] **Step 3: Crear `docker-compose.yml`**

```yaml
services:
  app_db:
    image: postgres:17
    environment:
      POSTGRES_DB: pgoptima
      POSTGRES_USER: pgoptima
      POSTGRES_PASSWORD: pgoptima
    ports:
      - "${APP_DB_PORT:-5433}:5432"
    volumes:
      - app_db_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U pgoptima -d pgoptima"]
      interval: 3s
      timeout: 3s
      retries: 20

  sandbox_db:
    image: postgres:17
    environment:
      POSTGRES_DB: sandbox
      POSTGRES_USER: sandbox_admin
      POSTGRES_PASSWORD: sandbox_admin
    ports:
      - "${SANDBOX_DB_PORT:-5434}:5432"
    volumes:
      - sandbox_db_data:/var/lib/postgresql/data
      - ./sandbox/init:/docker-entrypoint-initdb.d:ro
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U sandbox_admin -d sandbox"]
      interval: 3s
      timeout: 3s
      retries: 20

  app:
    build: .
    environment:
      PGOPTIMA_DEBUG: "true"
      PGOPTIMA_APP_DB_HOST: app_db
      PGOPTIMA_APP_DB_PORT: "5432"
      PGOPTIMA_APP_DB_NAME: pgoptima
      PGOPTIMA_APP_DB_USER: pgoptima
      PGOPTIMA_APP_DB_PASSWORD: pgoptima
      PGOPTIMA_SANDBOX_RO_DSN: postgresql://sandbox_ro:sandbox_ro@sandbox_db:5432/sandbox
      PGOPTIMA_SANDBOX_DDL_DSN: postgresql://sandbox_ddl:sandbox_ddl@sandbox_db:5432/sandbox
    ports:
      - "${APP_PORT:-8000}:8000"
    depends_on:
      app_db:
        condition: service_healthy
      sandbox_db:
        condition: service_healthy
    command: >
      sh -c "python manage.py migrate --noinput &&
             uvicorn pg_optima.config.asgi:application --host 0.0.0.0 --port 8000"

volumes:
  app_db_data:
  sandbox_db_data:
```

- [ ] **Step 4: Crear `.env.example`**

```dotenv
# Host-side runs (uv run ...). Docker Compose sets these for the app service.
PGOPTIMA_DEBUG=true
PGOPTIMA_DJANGO_SECRET_KEY=dev-only-change-me
PGOPTIMA_ALLOWED_HOSTS=["*"]

PGOPTIMA_APP_DB_HOST=localhost
PGOPTIMA_APP_DB_PORT=5433
PGOPTIMA_APP_DB_NAME=pgoptima
PGOPTIMA_APP_DB_USER=pgoptima
PGOPTIMA_APP_DB_PASSWORD=pgoptima

PGOPTIMA_SANDBOX_RO_DSN=postgresql://sandbox_ro:sandbox_ro@localhost:5434/sandbox
PGOPTIMA_SANDBOX_DDL_DSN=postgresql://sandbox_ddl:sandbox_ddl@localhost:5434/sandbox

# Real provider is opt-in; tests and evals use FakeLLMProvider.
PGOPTIMA_LLM_BASE_URL=https://api.openai.com/v1
PGOPTIMA_LLM_API_KEY=
PGOPTIMA_LLM_ROUTER_MODEL=gpt-4o-mini
PGOPTIMA_LLM_DIAGNOSIS_MODEL=gpt-4o-mini
PGOPTIMA_LLM_SYNTHESIS_MODEL=gpt-4o-mini
```

- [ ] **Step 5: Ampliar `.gitignore`**

Contenido final:

```text
.projectmem/events.jsonl
.projectmem/watch.pid
.projectmem/watch.log
.projectmem/structure.json

.venv/
__pycache__/
*.py[cod]
.env
.pytest_cache/
.ruff_cache/
.coverage
htmlcov/
dist/
build/
*.egg-info/
```

- [ ] **Step 6: Verificar que Compose y las bases arrancan**

Run: `docker compose config -q`
Expected: exit code 0, sin warnings.

Run: `docker compose up -d app_db sandbox_db`
Expected: ambos servicios `healthy`.

Run: `docker compose ps`
Expected: `app_db` y `sandbox_db` con estado `running (healthy)`.

- [ ] **Step 7: Verificar la app en contenedor (aún sin endpoints de negocio)**

Run: `docker compose up -d --build app`
Expected: build OK y contenedor arriba.

Run: `curl -fsS http://localhost:8000/api/v1/openapi.json | head -c 200`
Expected: JSON de OpenAPI, sin error de conexión. La ruta `/api/v1/health` llega en Fase 4.

- [ ] **Step 8: Commit**

```bash
git add Dockerfile .dockerignore docker-compose.yml .env.example .gitignore
git commit -m "chore: add Docker Compose stack for app and sandbox databases"
```

---

### Task 3: Init de `sandbox_db` y seed determinista

**Files:**

- Create: `sandbox/init/01-roles.sql`
- Create: `sandbox/init/02-schema.sql`
- Create: `sandbox/init/03-seed.sql`

- [ ] **Step 1: Crear `sandbox/init/01-roles.sql`**

```sql
CREATE ROLE sandbox_ro LOGIN PASSWORD 'sandbox_ro'
    NOSUPERUSER NOCREATEDB NOCREATEROLE;

CREATE ROLE sandbox_ddl LOGIN PASSWORD 'sandbox_ddl'
    NOSUPERUSER NOCREATEDB NOCREATEROLE;

GRANT CONNECT ON DATABASE sandbox TO sandbox_ro, sandbox_ddl;
GRANT USAGE ON SCHEMA public TO sandbox_ro, sandbox_ddl;
GRANT CREATE ON SCHEMA public TO sandbox_ddl;
```

- [ ] **Step 2: Crear `sandbox/init/02-schema.sql`**

```sql
SET ROLE sandbox_ddl;

CREATE TABLE customers (
    id BIGSERIAL PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    country TEXT NOT NULL,
    segment TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE products (
    id BIGSERIAL PRIMARY KEY,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price NUMERIC(10, 2) NOT NULL CHECK (price > 0)
);

CREATE TABLE orders (
    id BIGSERIAL PRIMARY KEY,
    customer_id BIGINT NOT NULL REFERENCES customers (id),
    status TEXT NOT NULL,
    total_amount NUMERIC(12, 2) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    paid_at TIMESTAMPTZ
);

CREATE TABLE order_items (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders (id),
    product_id BIGINT NOT NULL REFERENCES products (id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(10, 2) NOT NULL
);

CREATE TABLE audit_events (
    id BIGSERIAL PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id BIGINT NOT NULL,
    event_type TEXT NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

RESET ROLE;
```

- [ ] **Step 3: Crear `sandbox/init/03-seed.sql`**

```sql
SET ROLE sandbox_ddl;
SELECT setseed(0.42);

INSERT INTO customers (email, full_name, country, segment, created_at)
SELECT
    'customer' || i || '@example.com',
    'Customer ' || i,
    (ARRAY['ES', 'US', 'DE', 'FR', 'MX'])[1 + floor(random() * 5)::int],
    (ARRAY['retail', 'smb', 'enterprise'])[1 + floor(random() * 3)::int],
    TIMESTAMPTZ '2023-01-01 00:00:00+00' + (random() * 730) * INTERVAL '1 day'
FROM generate_series(1, 50000) AS s(i);

INSERT INTO products (sku, name, category, price)
SELECT
    'SKU-' || lpad(i::text, 5, '0'),
    'Product ' || i,
    (ARRAY['electronics', 'books', 'home', 'sports', 'beauty'])[1 + floor(random() * 5)::int],
    round((10 + random() * 490)::numeric, 2)
FROM generate_series(1, 5000) AS s(i);

INSERT INTO orders (customer_id, status, total_amount, created_at, paid_at)
SELECT
    1 + floor(random() * 50000)::int,
    status,
    round((5 + random() * 1500)::numeric, 2),
    ts,
    CASE
        WHEN status IN ('paid', 'shipped', 'delivered')
        THEN ts + (random() * 5) * INTERVAL '1 day'
    END
FROM (
    SELECT
        (ARRAY['pending', 'paid', 'shipped', 'delivered', 'cancelled'])[
            1 + floor(random() * 5)::int
        ] AS status,
        TIMESTAMPTZ '2024-01-01 00:00:00+00' + (random() * 730) * INTERVAL '1 day' AS ts
    FROM generate_series(1, 200000)
) AS generated;

INSERT INTO order_items (order_id, product_id, quantity, unit_price)
SELECT
    1 + floor(random() * 200000)::int,
    1 + floor(random() * 5000)::int,
    1 + floor(random() * 3)::int,
    round((10 + random() * 490)::numeric, 2)
FROM generate_series(1, 600000);

INSERT INTO audit_events (entity_type, entity_id, event_type, payload, created_at)
SELECT
    (ARRAY['order', 'customer', 'product'])[1 + floor(random() * 3)::int],
    1 + floor(random() * 200000)::int,
    (ARRAY['created', 'updated', 'cancelled', 'refunded'])[1 + floor(random() * 4)::int],
    jsonb_build_object('source', 'seed', 'seq', i),
    TIMESTAMPTZ '2024-01-01 00:00:00+00' + (random() * 730) * INTERVAL '1 day'
FROM generate_series(1, 300000) AS s(i);

ANALYZE;

GRANT SELECT ON ALL TABLES IN SCHEMA public TO sandbox_ro;

RESET ROLE;
```

- [ ] **Step 4: Recrear el volumen y sembrar**

Run: `docker compose down -v`
Run: `docker compose up -d sandbox_db`
Expected: init scripts sin errores; esperar `healthy`.

- [ ] **Step 5: Verificar recuentos exactos**

Run:

```bash
docker compose exec sandbox_db psql -U sandbox_ro -d sandbox -c "
SELECT 'customers' AS t, count(*) FROM customers
UNION ALL SELECT 'products', count(*) FROM products
UNION ALL SELECT 'orders', count(*) FROM orders
UNION ALL SELECT 'order_items', count(*) FROM order_items
UNION ALL SELECT 'audit_events', count(*) FROM audit_events;"
```

Expected: 50000, 5000, 200000, 600000, 300000.

- [ ] **Step 6: Verificar roles y ausencia de superusuario**

Run:

```bash
docker compose exec sandbox_db psql -U sandbox_admin -d sandbox -c "
SELECT rolname, rolsuper, rolcreatedb, rolcreaterole
FROM pg_roles WHERE rolname IN ('sandbox_ro', 'sandbox_ddl');"
```

Expected: dos filas con `rolsuper = f`, `rolcreatedb = f`, `rolcreaterole = f`.

- [ ] **Step 7: Verificar índices deliberadamente mínimos**

Run:

```bash
docker compose exec sandbox_db psql -U sandbox_ro -d sandbox -c "
SELECT indexname FROM pg_indexes WHERE schemaname = 'public' ORDER BY 1;"
```

Expected: solo 5 PKs, `customers_email_key` y `products_sku_key` (7 índices). Sin índices en `orders.customer_id`, `orders.status`, `order_items.order_id`.

- [ ] **Step 8: Commit**

```bash
git add sandbox
git commit -m "feat: seed deterministic e-commerce sandbox schema"
```

---

### Task 4: Prek, README y compuerta final de Fase 0

**Files:**

- Create: `prek.toml`
- Create: `README.md`

- [ ] **Step 1: Crear `prek.toml`**

```toml
[[repos]]
repo = "local"

[[repos.hooks]]
id = "ruff-check"
name = "ruff check"
language = "system"
entry = "uv run ruff check"
types = ["python"]

[[repos.hooks]]
id = "ruff-format"
name = "ruff format"
language = "system"
entry = "uv run ruff format --check"
types = ["python"]

[[repos.hooks]]
id = "ty-check"
name = "ty check"
language = "system"
entry = "uv run ty check"
pass_filenames = false
```

- [ ] **Step 2: Crear `README.md` mínimo**

```markdown
# pg-optima

Motor determinista de auditoría y optimización de consultas SQL para PostgreSQL.
Una optimización solo se acepta si demuestra equivalencia semántica exacta y
reducción de coste medida con `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`.

## Arranque

```bash
docker compose up -d
uv sync
uv run pytest
```

Especificación y arquitectura en `docs/`. Plan de fases en `docs/03-implementation-plan.md`.
```

- [ ] **Step 3: Formatear y validar hooks**

Run: `uv run ruff format .`
Run: `uv run prek validate-config prek.toml`
Expected: configuración válida.

Run: `uv run prek run --all-files`
Expected: todos los hooks pasan.

- [ ] **Step 4: Compuerta de verificación de Fase 0**

Run:

```bash
docker compose up -d app_db sandbox_db
docker compose exec sandbox_db psql -U sandbox_ro -d sandbox -c "SELECT count(*) FROM orders;"
uv run ruff check .
uv run ty check
```

Expected: `200000`; `All checks passed!`; ty sin errores.

- [ ] **Step 5: Commit**

```bash
git add prek.toml README.md
git commit -m "chore: add prek hooks and project README"
```

---

## Self-review

- **Cobertura Fase 0:** `uv`/`pyproject` (Task 1), Compose con dos PostgreSQL 17 y `app` (Task 2), roles + esquema + seed 1.15M (Task 3), `prek` + compuerta (Task 4).
- **Sin placeholders:** todos los pasos traen contenido o comandos ejecutables.
- **Consistencia de nombres:** `PGOPTIMA_*` de `env.py` coincide con Compose; `pg_optima.config.settings` coincide con `manage.py`, `asgi.py` y pytest; `prek.toml` es el nombre real que prek descubre.
- **Riesgo:** el seed usa `random()` con `setseed`; es determinista dentro de la misma imagen PostgreSQL 17, no entre versiones mayores.
