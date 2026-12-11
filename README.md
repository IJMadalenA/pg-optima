# pg-optima

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/logo-dark.svg">
    <img src="docs/assets/brand/logo-light.svg" alt="pg-optima — deterministic SQL audit" width="360">
  </picture>
</p>

<p align="center"><strong>deterministic SQL audit</strong> · PostgreSQL · Django · Unfold</p>

<p align="center">
  <a href="README.en.md">English</a> · <strong>Español</strong>
</p>

<p align="center">
  <a href="https://github.com/IJMAdalenA/pg-optima/actions/workflows/ci.yml"><img src="https://github.com/IJMAdalenA/pg-optima/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
</p>

`pg-optima` es un motor determinista de auditoría y optimización de consultas SQL para
PostgreSQL. Recibe una consulta de lectura, clasifica su complejidad, extrae metadatos reales
del catálogo y propone reescrituras o índices. Una propuesta solo se acepta si demuestra
**equivalencia semántica exacta** y una **reducción de coste medida** con
`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` en una instancia aislada.

El problema que resuelve es doble: los equipos reciben consultas lentas sin un diagnóstico
verificable, y las herramientas puramente generativas no pueden garantizar que el SQL
resultante devuelva lo mismo. `pg-optima` separa el juicio determinista (AST, sandbox,
oráculo) de la generación asistida por LLM.

<p align="center">
  <img src="docs/assets/walkthrough/pg-optima-walkthrough.gif" alt="Recorrido por el dashboard y el detalle de una auditoría" width="100%">
</p>

## Estado

- **647 tests** y **93.68 %** de cobertura.
- **18/18** casos de evaluación; `route_accuracy` y `status_accuracy` al 100 %.
- Reducción mediana: **−66.47 % buffers**, **−66.92 % tiempo** (orientativo según hardware).
- `ruff`, `format`, `ty`, `prek` y `bandit` limpios; SAST sin hallazgos.
- Dataset, reporte y runner reproducibles sin API key: `--provider fake`.
- Panel local server-rendered, sin SPA, sin CDN y sin telemetría.

## Qué incluye

- **Compuerta SQL fail-closed:** `sqlglot` rechaza multi-sentencia, DML/DDL, `COPY`,
  transacciones, locks, `SELECT INTO`, funciones peligrosas y NUL antes de gastar tokens.
- **Sandbox PostgreSQL aislado:** `sandbox_db` en su propia red, roles `sandbox_ro` y
  `sandbox_ddl`, timeouts y `ROLLBACK` obligatorio al crear índices temporales.
- **Equivalencia exacta:** `EXCEPT ALL` bidireccional y verificación posicional con
  `ROW_NUMBER` cuando hay `ORDER BY`; `LIMIT` sin orden determinista se marca y no se acepta
  por recuento de filas.
- **Bucle LLM acotado:** router, diagnóstico y síntesis con contratos Pydantic estrictos,
  proveedor OpenAI-compatible, `FakeLLMProvider` determinista y presupuesto de 16 000 tokens /
  0.15 USD por ejecución.
- **API y CLI:** Django-Ninja para `health`, `audits`, docs y OpenAPI; Typer para `audit`,
  `inspect-schema`, `eval` y `version`.
- **Panel de operación:** Django Admin + Unfold, dashboard de runs, errores persistidos,
  esquema/ERD Mermaid local, configuración no secreta en `app_db` y API key solo en entorno.
- **Evaluaciones:** 18 casos versionados que cubren seguridad, triviales, reescrituras,
  índices y trampas; métricas agregadas en `evals/report.json`.

## Identidad

La identidad parte de la paleta de PostgreSQL y del símbolo **Optima Orbit**: una órbita azul
con núcleo naranja. El wordmark usa `pg-optima` y el slogan **deterministic SQL audit**.

| Rol | Color |
| :--- | :--- |
| Azul principal | `#336791` |
| Azul oscuro | `#0064A5` |
| Azul claro | `#008BB9` |
| Gris estructural | `#585858` |
| Naranja de foco | `#D24B03` / `#F26522` |

El azul se usa para navegación y acciones; el naranja se reserva para marca y foco. Los
estados conservan verde/ámbar/rojo para no confundir semántica con identidad. Los assets SVG
viven en [`docs/assets/brand/`](docs/assets/brand/) y en
[`src/pg_optima/features/dashboard/static/brand/`](src/pg_optima/features/dashboard/static/brand/);
se sirven localmente, sin CDN ni fuentes externas. El social preview está en
[`docs/assets/brand/social-preview.png`](docs/assets/brand/social-preview.png).

## Panel local

El panel vive en `/dashboard/` y usa Django Admin + Unfold para autenticación y configuración.
Muestra runs, hallazgos, errores persistidos, métricas y el esquema con ERD Mermaid; la
configuración no secreta se guarda en `app_db`. La API key solo se lee del entorno.

![Dashboard de pg-optima](docs/assets/screenshots/dashboard.png)

```bash
uv run python manage.py createsuperuser
```

Las capturas usan datos de ejemplo locales; las credenciales y los volúmenes no se
versionan.

| Hallazgos | Detalle de run |
| :---: | :---: |
| ![Hallazgos](docs/assets/screenshots/runs.png) | ![Detalle](docs/assets/screenshots/run-detail.png) |
| **Errores** | **Esquema** |
| ![Errores](docs/assets/screenshots/errors.png) | ![Esquema](docs/assets/screenshots/schema.png) |
| **Configuración** | **Admin** |
| ![Configuración](docs/assets/screenshots/settings.png) | ![Admin](docs/assets/screenshots/admin.png) |

El refactor de Unfold unifica el shell: `SystemSettings`, `User` y `Group` usan las clases de
Unfold; auditoría es read-only con etiquetas de estado/ruta y filtros horizontales; el
dashboard usa componentes oficiales (`container`, `card`, `text`, `title`, `table` y chart
`line`). El detalle completo está en [`docs/adr/004-local-admin-dashboard.md`](docs/adr/004-local-admin-dashboard.md)
y en la [spec de marca](docs/superpowers/specs/2026-12-11-brand-postgresql-palette-design.md).

## Arquitectura

```mermaid
flowchart LR
    CLI["CLI (Typer)"] --> COMP["Composición"]
    API["API (Django-Ninja)"] --> COMP
    ADMIN["Admin + Unfold"] --> DASH["Dashboard server-rendered"]
    DASH --> REPO["Persistencia"]
    DASH --> SB[("sandbox_db\nPostgreSQL aislado")]
    COMP --> ORQ["Orquestador"]
    ORQ --> CORE["Core puro\n(sqlglot, plan, presupuesto)"]
    ORQ --> LLM["LLM Provider\nopenai | fake"]
    ORQ --> SB
    ORQ --> REPO
    REPO --> APP[("app_db\nPostgreSQL")]
```

El núcleo (`src/pg_optima/core/`) es puro y sin I/O. La capa imperativa inyecta adaptadores
para LLM, sandbox y repositorio. La CLI y la API comparten los mismos casos de uso. El panel
lee el mismo repositorio y el mismo catálogo del sandbox.

## Arranque rápido

Prerrequisitos: `uv`, Docker y Compose.

```bash
cp .env.example .env
uv sync
docker compose up -d --wait
uv run python manage.py createsuperuser
```

El primer arranque construye la imagen, levanta `app_db`, `sandbox_db` y la API, y espera a
que el seed determinista termine. Entra por `http://127.0.0.1:8000/admin/login/`;
`/` redirige a `/dashboard/`.

Tras cambiar `src/` o dependencias:

```bash
docker compose up -d --build app
```

La equivalencia es exacta también cuando la consulta lleva `LIMIT`: nunca se acepta una
candidata solo por coincidir en el recuento de filas. Si un `sandbox_db` antiguo quedó sin los
roles o el seed esperados, reinicia desde cero con `docker compose down -v && docker compose up
-d --wait` (borra ambos volúmenes y vuelve a sembrar los datos).

## API y CLI

| Superficie | Uso |
| :--- | :--- |
| `GET /api/v1/health` | Estado de `app_db` y `sandbox_db`. |
| `POST /api/v1/audits` | Lanza una auditoría (`sql`, `max_iterations`, `allow_index_advisory`, `max_cost_usd`). |
| `GET /api/v1/audits` | Lista paginada con filtros de estado, ruta y fechas. |
| `GET /api/v1/audits/{run_id}` | Detalle con iteraciones, métricas y candidata. |
| `/api/v1/docs` · `/api/v1/openapi.json` | Swagger local y contrato OpenAPI. |

```bash
uv run pg-optima inspect-schema --tables orders
uv run pg-optima eval --dataset evals/dataset/benchmark_queries.json --provider fake
uv run pg-optima audit --sql "SELECT * FROM orders WHERE customer_id = 42"
```

`audit` usa el proveedor real y requiere `PGOPTIMA_LLM_API_KEY`; `inspect-schema` y `eval
--provider fake` funcionan sin clave y sin red externa.

## Evaluaciones

Resultados de `--provider fake` sobre el corpus versionado. Datos copiados de
[`evals/report.json`](evals/report.json), generado por el runner con tres ejecuciones
consecutivas estables en los campos deterministas.

| Métrica | Valor |
| :--- | ---: |
| Casos ejecutados | 18 |
| Casos superados | 18/18 |
| Fallidos | 0 |
| `route_accuracy` | 100.00 % |
| `status_accuracy` | 100.00 % |
| Equivalencia semántica (aceptados + parciales) | 100.00 % |
| Éxito de optimización (10 optimizables) | 100.00 % |
| Reducción mediana de buffers | 66.47 % |
| Reducción mediana de tiempo | 66.92 % |
| Iteraciones medias | 0.89 |
| Tokens totales / medios | 6400 / 355.56 |
| Tokens de prompt / completion | 4800 / 1600 |
| Coste estimado | 0.0048 USD |
| `accepted` / `partial_improvement` | 10 / 0 |
| `no_improvement_found` / `rejected` / `trivial_pass` | 2 / 3 / 3 |

La reducción de tiempo es orientativa: `EXPLAIN ANALYZE` depende de caché y hardware. El
66.92 % de la tabla es el valor guardado en `evals/report.json`; en ejecuciones reales la
mediana de tiempo se ha observado en un rango aproximado de 66.7 %–69.4 %. Las medianas de
buffers y el resto de campos deterministas no cambiaron.

## Seguridad y límites

La política de reporte y el modelo de despliegue están en [`SECURITY.md`](SECURITY.md).
No expongas este stack a una red no confiable.

- **Sandbox aislado:** las consultas se ejecutan en `sandbox_db`, separado de `app_db` y sin
  acceso a producción.
- **Roles sin privilegios:** `sandbox_ro` solo puede leer; `sandbox_ddl` puede crear índices
  temporales, pero no es superusuario ni puede leer archivos del servidor.
- **Rollback forzado:** todo índice de benchmark se crea dentro de una transacción y se
  revierte en `finally`. Nunca se ejecuta `COMMIT`; `CONCURRENTLY` está prohibido.
- **Camino fake sin red:** `--provider fake` no lee API keys, no construye clientes HTTP y
  funciona con la red inalcanzable.
- **Límites:** presupuesto de 16000 tokens y 0.15 USD por ejecución, timeout global de 90 s,
  `statement_timeout` de 5 s en lectura y 10 s en creación de índices.
- **Alcance de la suite:** 18 casos SQL; el proveedor fake mide el motor y la calibración del
  corpus, **no** la calidad de un LLM real. Los tiempos varían según el hardware.

### Alcance local aceptado

| Riesgo | Aceptación |
| :--- | :--- |
| C1: sin autenticación ni rate limit en la API | Solo local/loopback |
| C2: loopback sin TLS | Solo local/loopback |
| C3: `feedback_detail` crudo al LLM | Solo local/loopback |
| C8: sin hardening de errores de producción | Solo local/loopback |

No expongas la API ni uses datos reales sin añadir autenticación, TLS y errores sanitizados.
El panel y la API están pensados para un único operador local.

## Verificación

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

## Documentación

- [Especificación funcional y técnica](docs/01-spec.md)
- [Arquitectura](docs/02-architecture.md)
- [Plan de implementación](docs/03-implementation-plan.md)
- [Decisiones (ADR)](docs/04-decisions.md)
- [Política de seguridad](SECURITY.md)
- [ADR 001: compuerta SQL fail-closed](docs/adr/001-sql-guard-fail-closed.md)
- [ADR 002: equivalencia exacta y rollback](docs/adr/002-exact-equivalence-and-rollback.md)
- [ADR 003: proveedor fake determinista y presupuesto](docs/adr/003-deterministic-fake-provider-budget.md)
- [ADR 004: panel local de administración y dashboard](docs/adr/004-local-admin-dashboard.md)
- [Diseño de marca PostgreSQL + Optima Orbit](docs/superpowers/specs/2026-12-11-brand-postgresql-palette-design.md)

## Licencia

Distribuido bajo la licencia MIT. Consulta [`LICENSE`](LICENSE).
