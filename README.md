# pg-optima

![Logotipo de pg-optima: órbita azul con núcleo naranja](docs/assets/brand/logo-light.svg)

Identidad visual inspirada en PostgreSQL: azul para precisión, naranja para el foco y grises para la estructura.

`pg-optima` es un motor determinista de auditoría y optimización de consultas SQL para
PostgreSQL. Recibe una consulta de lectura, clasifica su complejidad, extrae metadatos reales
del catálogo y propone reescrituras o índices. Una propuesta solo se acepta si demuestra
**equivalencia semántica exacta** y una **reducción de coste medida** con
`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` en una instancia aislada.

El problema que resuelve es doble: los equipos reciben consultas lentas sin un diagnóstico
verificable, y las herramientas puramente generativas no pueden garantizar que el SQL
resultante devuelva lo mismo. `pg-optima` separa el juicio determinista (AST, sandbox,
oráculo) de la generación asistida por LLM.

![Dashboard de pg-optima](docs/assets/screenshots/dashboard.png)

## Panel local

El panel de operación vive en `/dashboard/` y usa Django Admin + Unfold para autenticación y
configuración. Muestra runs, hallazgos, errores persistidos, métricas y el esquema con ERD
Mermaid; la configuración no secreta se guarda en `app_db`. La API key solo se lee del entorno.

![Dashboard de pg-optima](docs/assets/screenshots/dashboard.png)

```bash
uv run python manage.py createsuperuser
```

Las capturas usan datos de demostración locales; las credenciales y los volúmenes no se
versionan.

| Hallazgos | Detalle de run |
| :---: | :---: |
| ![Hallazgos](docs/assets/screenshots/runs.png) | ![Detalle](docs/assets/screenshots/run-detail.png) |
| **Errores** | **Esquema** |
| ![Errores](docs/assets/screenshots/errors.png) | ![Esquema](docs/assets/screenshots/schema.png) |
| **Configuración** | **Admin** |
| ![Configuración](docs/assets/screenshots/settings.png) | ![Admin](docs/assets/screenshots/admin.png) |


## Patrones agénticos

1. **Routing:** una compuerta AST con `sqlglot` rechaza SQL inseguro o inválido sin gastar
   tokens; una medición base cortocircuita consultas ya óptimas (`TRIVIAL_PASS`). Solo lo que
   supera ambas barreras se envía al clasificador ligero (`REWRITE_ONLY` o
   `INDEX_ADVISORY`).
2. **Prompt Chaining:** el flujo se divide en extracción determinista de esquema, diagnóstico
   estructurado y síntesis de la candidata. Cada paso usa contratos Pydantic estrictos y
   recibe únicamente el contexto que necesita.
3. **Evaluator-Optimizer:** cada candidata pasa por validación AST, ejecución aislada,
   equivalencia exacta y medición de mejora. Si falla, el feedback estructurado vuelve a la
   siguiente iteración, hasta un máximo configurable.

## Arquitectura

```mermaid
flowchart LR
    CLI["CLI (Typer)"] --> COMP["Composición"]
    API["API (Django-Ninja)"] --> COMP
    COMP --> ORQ["Orquestador"]
    ORQ --> CORE["Core puro\n(sqlglot, plan, presupuesto)"]
    ORQ --> LLM["LLM Provider\nopenai | fake"]
    ORQ --> SB[("sandbox_db\nPostgreSQL aislado")]
    ORQ --> REPO["Persistencia"]
    REPO --> APP[("app_db\nPostgreSQL")]
```

El núcleo (`src/pg_optima/core/`) es puro y sin I/O. La capa imperativa inyecta adaptadores
para LLM, sandbox y repositorio. La CLI y la API comparten los mismos casos de uso.

## Arranque rápido

Prerrequisitos: `uv sync` y crear `.env` a partir de `.env.example`.

```bash
docker compose up -d --wait
uv run pg-optima eval --dataset evals/dataset/benchmark_queries.json --provider fake
```

El primer comando levanta `app_db`, `sandbox_db` y la API, y espera a que el seed determinista
termine. El segundo ejecuta la suite completa sin API key y sin red.

La equivalencia es exacta también cuando la consulta lleva `LIMIT`: nunca se acepta una
candidata solo por coincidir en el recuento de filas. Si un `sandbox_db` antiguo quedó sin los
roles o el seed esperados, reinicia desde cero con `docker compose down -v && docker compose up
-d --wait` (borra ambos volúmenes y vuelve a sembrar los datos).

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

## Panel local (Django Admin + Unfold)

Panel de observabilidad para un único operador, servido solo en loopback. Usa
Django Admin con el tema Unfold (`django-unfold==0.112.0`) y vistas
server-rendered que heredan el shell del Admin.

```bash
docker compose up -d --build app
docker compose exec -T app python manage.py migrate
docker compose exec -T app python manage.py createsuperuser
# Alternativa local:
uv run python manage.py createsuperuser
```

Entra por `http://127.0.0.1:8000/admin/login/`; `/` redirige a
`http://127.0.0.1:8000/dashboard/`. Todas las páginas exigen usuario staff y
están pensadas para loopback.

| Ruta | Contenido |
| :--- | :--- |
| `/dashboard/` | Salud de `app_db`/`sandbox_db`, contadores, coste y tokens, tendencia de 14 días, top 5 consultas lentas y últimas runs. |
| `/dashboard/runs/` | Filtros por estado, ruta, `failure_code`, fechas y texto SQL; paginación de 25. |
| `/dashboard/runs/<uuid>/` | SQL original y candidata, diff, métricas baseline vs mejor, índices propuestos e iteraciones. |
| `/dashboard/errors/` | Runs fallidas e iteraciones con `failure_code`; solo datos persistidos, sin logs. |
| `/dashboard/schema/` | Tablas, columnas, índices y claves foráneas del sandbox, más ERD Mermaid generado localmente. |
| `/dashboard/settings/` | Edición de la configuración no secreta. |

`/admin/` expone usuarios y grupos, y los modelos de auditoría en solo lectura.
`SystemSettings` (fila única en `app_db`) sobrescribe `.env` para el siguiente
run: modelos, `llm_base_url`, presupuesto, timeouts y `max_iterations` (1–5). La
API key no se muestra ni se guarda: solo se lee `PGOPTIMA_LLM_API_KEY` y la
página indica si está configurada. En la API, `max_iterations` es opcional; si
se omite, se usa el valor efectivo. No hay caché: guardar aplica los valores en
la siguiente ejecución.

Para poblar el panel:

```bash
uv run pg-optima eval --dataset evals/dataset/benchmark_queries.json --provider fake
```

Mermaid v12.4.1 está vendorizado en `static/dashboard/vendor/` (sin CDN) y el
texto `erDiagram` queda visible como fallback. El panel no cambia el alcance de
seguridad: C1/C2/C3/C8 siguen aceptados solo para local/loopback. Ver
[ADR 004](docs/adr/004-local-admin-dashboard.md).

## Seguridad y límites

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
| C1: sin autenticación ni rate limit | Solo local/loopback |
| C2: loopback sin TLS | Solo local/loopback |
| C3: `feedback_detail` crudo al LLM | Solo local/loopback |
| C8: sin hardening de errores de producción | Solo local/loopback |

No expongas la API ni uses datos reales sin añadir autenticación, TLS y errores sanitizados.

## Verificación

```bash
uv run pg-optima eval --dataset evals/dataset/benchmark_queries.json --provider fake
uv run pytest --cov=pg_optima --cov-fail-under=90
uv run ruff check .
uv run ruff format --check .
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
- [ADR 001: compuerta SQL fail-closed](docs/adr/001-sql-guard-fail-closed.md)
- [ADR 002: equivalencia exacta y rollback](docs/adr/002-exact-equivalence-and-rollback.md)
- [ADR 003: proveedor fake determinista y presupuesto](docs/adr/003-deterministic-fake-provider-budget.md)
- [ADR 004: panel local de administración y dashboard](docs/adr/004-local-admin-dashboard.md)
