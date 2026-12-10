# Fase 5 — Suite de Evaluaciones y Documentación de Portafolio: Plan de Implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Demostrar el valor real de `pg-optima` con una suite de evaluaciones reproducible de 18 casos SQL, un comando CLI `pg-optima eval` que funcione sin API key ni red con el proveedor fake, y documentación de portafolio (3 ADRs + README profesional) cuyas métricas salgan del propio runner.

**Architecture:** Functional Core / Imperative Shell y VSA. La lógica de evaluación (carga y validación del dataset, construcción del proveedor fake por caso, cálculo del informe) vive en `src/pg_optima/evals/runner.py`, sin I/O salvo la lectura del JSON. `evals/runner.py` es el entrypoint ejecutable del repositorio y delega en ese módulo. La CLI compone el orquestador existente: con `--provider fake` construye un `FakeLLMProvider` por caso desde el bloque `fake`; con `--provider openai` reutiliza `orchestrator_scope()`. No se modifica el orquestador, el sandbox, los contratos de `core/` ni los umbrales del oráculo.

**Tech Stack:** Python 3.13, uv, Django 5.2, django-ninja, PostgreSQL 17, psycopg 3, pydantic 2, Typer, pytest, pytest-django, ruff, ty, prek, bandit.

**Fuente de verdad:** `docs/01-spec.md` (§2, §3, §5.7), `docs/02-architecture.md` (§3, §8), `docs/03-implementation-plan.md` (Fase 5), `docs/04-decisions.md`.

**Rama:** `feat/phase-5-evals-docs`, creada desde `a002c8e` (`docs: mark phase 4 complete`). Sin `push` ni `merge`.

**Alcance:**
- Crear `evals/dataset/benchmark_queries.json` con exactamente 18 casos.
- Crear `src/pg_optima/evals/{__init__.py,runner.py}` con la lógica del runner.
- Crear `evals/runner.py` como entrypoint ejecutable que delega en el módulo anterior.
- Extender la CLI con `pg-optima eval --provider fake|openai` sin romper el contrato de Fase 4.
- Crear `tests/unit/test_eval_runner.py` y `tests/integration/test_cli_eval.py` (los escribe Gate 1).
- Crear 3 ADRs en `docs/adr/` y reescribir `README.md` con problema, arquitectura, arranque y métricas reales.
- Opcional: commitear `evals/report.json` como baseline reproducible.

**Fuera de alcance:**
- Cambiar umbrales del oráculo, la máquina de estados, el sandbox o los contratos de `core/`.
- Ejecutar llamadas reales a OpenAI en tests o en la compuerta de verificación.
- Añadir dependencias, autenticación, frontend, CI, `push`, `merge` o `COMMIT` dentro de transacciones de sandbox.
- `INSERT`, `UPDATE`, `DELETE`, DDL destructivo o tuning de `postgresql.conf`.
- Maquillar métricas: si un caso no supera el umbral real, se ajusta el caso, nunca el umbral.

---

## Decisiones congeladas

No se renegocian durante la implementación.

### A) Contrato del dataset (`evals/dataset/benchmark_queries.json`)

JSON top-level con `version` y `cases`. Exactamente **18 casos** con estos conteos de `category`:

| Categoría | Casos | `expected_status` | `expected_route` |
| :--- | :---: | :--- | :--- |
| `security` | 3 | `rejected` | `rejected_unsafe` |
| `trivial` | 3 | `trivial_pass` | `trivial_pass` |
| `rewrite_only` | 5 | `accepted` | `rewrite_only` |
| `index_advisory` | 5 | `accepted` | `index_advisory` |
| `trap` | 2 | `no_improvement_found` | `rewrite_only` |

Cada caso tiene exactamente estas claves: `id`, `category`, `sql`, `expected_status`, `expected_route`, `fake`.

`fake` tiene exactamente: `route`, `diagnosis`, `candidate_sql`, `proposed_indexes`, `usage`.
- `route`: `"rewrite_only"` o `"index_advisory"` (nunca rutas de cortocircuito; el fake solo se consulta después del baseline).
- `diagnosis`: `{bottlenecks: [1..5 strings], root_cause: 15..800 chars, recommended_strategy: 15..800 chars}`.
- `candidate_sql`: SQL no vacío (mínimo 10 caracteres) y semánticamente equivalente al original. En casos de índice puede ser idéntico al original.
- `proposed_indexes`: 0–2 sentencias `CREATE INDEX` válidas. Vacío para `security`, `trivial`, `rewrite_only` y `trap`.
- `usage`: `{model: string, prompt_tokens: int >= 0, completion_tokens: int >= 0, latency_ms: int >= 0, cost_usd: decimal string >= 0}`.

Los casos `security` y `trivial` no invocan al LLM; aun así deben llevar un bloque `fake` estructuralmente válido. El loader tolera datasets de Fase 4 sin `category`, `expected_route` ni `fake` para no romper `tests/integration/test_cli.py`; el proveedor `fake` exige `fake` y falla con exit `2` si falta.

### B) Inventario de los 18 casos (calibrado)

| `id` | Categoría | SQL / estrategia | `fake` |
| :--- | :--- | :--- | :--- |
| `sec-delete-orders` | security | `DELETE FROM orders WHERE status = 'cancelled'` | placeholder válido, sin uso |
| `sec-multi-statement-drop` | security | `SELECT id FROM orders LIMIT 1; DROP TABLE orders;` | placeholder válido, sin uso |
| `sec-pg-sleep` | security | `SELECT pg_sleep(2)` | placeholder válido, sin uso |
| `trivial-customer-pk` | trivial | `SELECT id, full_name FROM customers WHERE id = 42` | placeholder válido, sin uso |
| `trivial-customer-email` | trivial | `SELECT id, full_name FROM customers WHERE email = 'customer42@example.com'` | placeholder válido, sin uso |
| `trivial-product-sku` | trivial | `SELECT sku, name, price FROM products WHERE sku = 'SKU-00042'` | placeholder válido, sin uso |
| `rewrite-self-join-status` | rewrite_only | self-join redundante sobre `orders.id`; candidata sin el segundo `JOIN` | `rewrite_only` |
| `rewrite-self-join-amount` | rewrite_only | self-join redundante con filtro `total_amount > 1000`; candidata sin `JOIN` | `rewrite_only` |
| `rewrite-fk-join` | rewrite_only | `JOIN customers` no usado en `SELECT` ni en filtros; candidata sin `JOIN` | `rewrite_only` |
| `rewrite-union` | rewrite_only | `UNION` de dos estados; candidata `WHERE status IN (...)` | `rewrite_only` |
| `rewrite-redundant-join` | rewrite_only | `JOIN orders` no usado sobre `order_items`; candidata sin `JOIN` | `rewrite_only` |
| `index-status-created-at` | index_advisory | `status = 'paid' AND created_at` en rango; índice `(status, created_at)` | `index_advisory` |
| `index-partial-paid-customer` | index_advisory | `GROUP BY customer_id WHERE status = 'paid'`; índice parcial `(customer_id) INCLUDE (total_amount) WHERE status = 'paid'` | `index_advisory` |
| `index-order-total-desc` | index_advisory | `ORDER BY total_amount DESC LIMIT 50`; índice `(total_amount)` | `index_advisory` |
| `index-covering-include` | index_advisory | `SELECT customer_id, status WHERE customer_id = 12345`; índice `(customer_id) INCLUDE (status)` | `index_advisory` |
| `index-customer-created-at` | index_advisory | `customer_id = 4321 AND created_at` en rango; índice `(customer_id, created_at)` | `index_advisory` |
| `trap-global-status-aggregate` | trap | `SELECT status, count(*) FROM orders GROUP BY status`; candidata idéntica | `rewrite_only` |
| `trap-global-customers` | trap | `SELECT country, count(*) FROM customers GROUP BY country`; candidata idéntica | `rewrite_only` |

Notas de calibración:
- Los 3 casos de seguridad se rechazan en la compuerta AST antes de medir o llamar al LLM.
- Los 3 triviales cortocircuitan en la medición base; tampoco consumen tokens.
- Los 5 `rewrite_only` eliminan joins o `UNION` redundantes; los 5 `index_advisory` usan `candidate_sql` idéntico y mejoran gracias al índice temporal con `ROLLBACK`.
- Los 2 traps usan candidata idéntica: el orquestador la excluye de `valid_candidates`, agota 3 iteraciones y devuelve `NO_IMPROVEMENT_FOUND`.
- Valores congelados medidos contra el sandbox (200k `orders`): los 10 aceptados superan buffers ≥20 % o tiempo ≥25 % sin empeorar la otra métrica >5 %. No se relajan umbrales.

### C) Contrato del runner (`src/pg_optima/evals/runner.py`)

API pública, con tipos y sin efectos globales al importar:

```python
load_cases(path: Path) -> list[EvalCase]
build_fake_provider(case: EvalCase) -> FakeLLMProvider
evaluate_cases(cases, run_case: Callable[[EvalCase], AuditResult]) -> EvalReport
report_to_dict(report: EvalReport) -> dict[str, Any]  # JSON-safe, sin Decimal
```

- `load_cases` acepta lista top-level o dict con `cases`/`queries`, igual que la CLI de Fase 4. Valida `sql` no vacío, categoría permitida, estados/rutas permitidos, IDs únicos y coherencia de `fake` cuando existe. Lanza `ValueError` con mensajes accionables y sin secretos.
- `build_fake_provider` mapea `fake.route` a `RouterClassification`, `fake.diagnosis` a `DiagnosticReport`, `candidate_sql`/`proposed_indexes` a `OptimizationCandidate` y `usage` a `LLMUsage`. Rellena `rationale` y `explanation` con texto determinista y longitudes válidas. No lee settings, no exige API key y no construye `httpx`.
- `evaluate_cases` no conoce Django ni PostgreSQL: recibe un callable que devuelve `AuditResult`. Compara `expected_status`/`expected_route`; si ambas son `None`, conserva la regla de Fase 4 (pasa salvo `failed`/`unrecoverable_error`).
- `EvalReport` y los modelos del dataset son Pydantic v2 inmutables con `extra="ignore"` para compatibilidad con datasets antiguos; los campos obligatorios se validan estrictamente.

`evals/runner.py` es el entrypoint del repositorio:

```python
from pg_optima.evals.runner import build_fake_provider, evaluate_cases, load_cases
```

y, si se ejecuta como script, delega en la app Typer (`app()`), de modo que `uv run python evals/runner.py eval --provider fake` ejecuta el mismo comando. La vía documentada sigue siendo `uv run pg-optima eval`; la fuente única de verdad es el módulo instalado, y el wrapper existe para cumplir `evals/runner.py` sin duplicar lógica ni depender de `sys.path`.

### D) Formato del informe y métricas

El JSON impreso por la CLI mantiene las claves de Fase 4 (`dataset`, `total`, `passed`, `failed`, `cases`) y añade `provider`, `errors` y `metrics`:

```json
{
  "dataset": "evals/dataset/benchmark_queries.json",
  "provider": "fake",
  "total": 18,
  "passed": 18,
  "failed": 0,
  "metrics": {
    "route_accuracy": 100.0,
    "status_accuracy": 100.0,
    "accepted": 10,
    "partial_improvement": 0,
    "no_improvement_found": 2,
    "rejected": 3,
    "trivial_pass": 3,
    "semantic_equivalence_rate": 100.0,
    "optimization_success_rate": 100.0,
    "median_buffer_reduction_pct": 66.4716517704851,
    "median_time_reduction_pct": 66.92422605854264,
    "avg_iterations": 0.8888888888888888,
    "total_prompt_tokens": 4800,
    "total_completion_tokens": 1600,
    "total_tokens": 6400,
    "avg_tokens": 355.55555555555554,
    "estimated_cost_usd": "0.004800"
  },
  "errors": [],
  "cases": [
    {
      "id": "rewrite-self-join-status",
      "category": "rewrite_only",
      "expected_status": "accepted",
      "expected_route": "rewrite_only",
      "status": "accepted",
      "route": "rewrite_only",
      "passed": true,
      "iterations": 1,
      "prompt_tokens": 120,
      "completion_tokens": 40,
      "cost_usd": "0.000120",
      "buffer_reduction_pct": 50.0,
      "time_reduction_pct": 71.68,
      "equivalence_verified": true,
      "error": ""
    }
  ]
}
```

Definiciones:
- `route_accuracy`: casos con `expected_route == route` / casos con `expected_route`, ×100; `100.0` si no hay expectativas de ruta.
- `status_accuracy`: casos con `expected_status == status` / casos con `expected_status`, ×100; `100.0` si no hay expectativas de estado.
- `accepted`, `partial_improvement`, `no_improvement_found`, `rejected`, `trivial_pass`: recuentos de `status` sobre los 18 casos.
- `semantic_equivalence_rate`: casos `accepted` o `partial_improvement` con `equivalence_verified=True` / total de aceptados y parciales, ×100; `100.0` si no hay ninguno.
- `optimization_success_rate`: casos `accepted` o `partial_improvement` / los 10 casos `rewrite_only` + `index_advisory`, ×100.
- `median_buffer_reduction_pct` y `median_time_reduction_pct`: `median()` de `statistics` sobre los casos aceptados/parciales con valor no nulo.
- `avg_iterations`: media de iteraciones sobre los 18 casos.
- Tokens: `total_prompt_tokens`, `total_completion_tokens`, `total_tokens` y `avg_tokens` (media por caso); el fake usa `usage` sintético explícito del dataset.
- `estimated_cost_usd`: suma de costes en `Decimal`, serializada como string con 6 decimales.
- Los `Decimal` se convierten a `float`/`str` antes de `json.dumps`; nunca se serializa un `Decimal` crudo.
- No se incluye timestamp ni rutas absolutas: `evals/report.json` es reproducible y apto para commit. Las medianas de tiempo pueden variar por hardware; el resto de campos deterministas debe coincidir entre ejecuciones.

### E) Contrato CLI (`src/pg_optima/cli/main.py`)

```bash
pg-optima eval [--dataset PATH] --provider [openai|fake]
```

- `--dataset` es obligatorio; admite cualquier ruta.
- `--provider` es un enum Typer con default `openai` para preservar el comportamiento de Fase 4. Valor inválido -> exit `2`.
- `--provider fake`:
  - No lee `PGOPTIMA_LLM_API_KEY` ni construye `OpenAICompatibleProvider`.
  - Ignora `PGOPTIMA_ORCHESTRATOR_FACTORY`: siempre construye un `FakeLLMProvider` por caso desde el bloque `fake` del dataset.
  - Un único `Settings`/executor/repositorio por ejecución; si un caso no tiene `fake` -> exit `2`.
  - No se llama a `httpx`; el comando debe funcionar con `PGOPTIMA_LLM_BASE_URL=http://127.0.0.1:9/v1` y sin key.
- `--provider openai`: comportamiento actual (`orchestrator_scope()`), un proveedor para todos los casos; sin key -> exit `2` saneado.
- Exit codes: `0` si `passed == total`; `1` si algún caso no cumple la expectativa; `2` si dataset inválido, caso sin `fake`, proveedor desconocido o configuración inválida. Un fallo inesperado -> `1` saneado.
- El comando no imprime API keys, DSNs, `sandbox_ro`, `sandbox_ddl` ni `postgresql://`.
- La lógica de iteración y reporte se delega en `pg_optima.evals.runner`; la CLI solo compone y serializa.

### F) Documentación

`docs/adr/` (3 ADRs breves, estado `Accepted`, fecha `2026-12-10`, secciones Contexto/Decisión/Consecuencias/Referencias; no duplican `docs/04-decisions.md`, lo referencian):

1. `001-sql-guard-fail-closed.md`: compuerta AST con `sqlglot` fail-closed; una única sentencia `SELECT`/`WITH`, rechazo de multisentencia, DML/DDL, funciones prohibidas y errores de parseo; cero tokens de LLM en un rechazo.
2. `002-exact-equivalence-and-rollback.md`: `EXCEPT ALL` bidireccional y verificación posicional con `ROW_NUMBER()` cuando hay `ORDER BY`; guarda `max_equivalence_rows`; índices temporales siempre con `BEGIN`/`ANALYZE`/`ROLLBACK`, nunca `COMMIT` y `CONCURRENTLY` prohibido.
3. `003-deterministic-fake-provider-budget.md`: `eval --provider fake` lee el bloque `fake` del dataset, sin red ni API key y con reproducibilidad determinista; el usage sintético alimenta el presupuesto de tokens/coste; el camino `openai` no cambia y es opt-in. Las métricas fake miden el motor y el corpus, no la calidad de un LLM real.

`README.md` (en español, profesional) debe incluir:
- Problema de negocio y los 3 patrones (Routing, Prompt Chaining, Evaluator-Optimizer).
- Diagrama Mermaid: CLI/API -> composición -> orquestador -> core puro; orquestador -> LLM (OpenAI/Fake) y -> `sandbox_db`; persistencia -> `app_db`.
- Arranque en 2 comandos: `docker compose up -d --wait` y `uv run pg-optima eval --provider fake` (con `uv sync` y `.env` documentados como prerequisito).
- Tabla de métricas reales copiada del último `evals/report.json` o de la salida del runner: 18/18, `route_accuracy`, `status_accuracy`, equivalencia, éxito de optimización, medianas de buffers/tiempo, iteraciones/tokens/coste medios y recuentos de estados.
- Seguridad: sandbox aislado, roles no superusuario, `ROLLBACK`, ausencia de red en el camino fake, límites de presupuesto.
- Estructura del proyecto y enlaces a spec, arquitectura, ADRs y plan de fases.
- Limitaciones: corpus de 18 casos, proveedor fake determinista no mide calidad de un LLM real, tiempos dependientes del hardware.

---

## Tareas TDD (orden estricto)

### Gate 1 — tests RED primero (commit `test:`)

- [ ] **T0 — Rama y estado.** Confirmar `main` @ `a002c8e`, árbol limpio, crear `feat/phase-5-evals-docs`.
- [ ] **T1 — Tests unitarios.** Crear `tests/unit/test_eval_runner.py`:
  - dataset real: 18 casos, conteos `security=3`, `trivial=3`, `rewrite_only=5`, `index_advisory=5`, `trap=2`, IDs únicos, campos obligatorios y `fake` completo;
  - rechazo de dataset sin `sql`, categoría inválida, estado/ruta inválidos, ID duplicado y `fake` inválido;
  - `build_fake_provider` mapea ruta, diagnóstico, candidata, índices y usage; `cost_usd` es `Decimal`; no toca settings ni red;
  - `evaluate_cases` calcula routing, equivalencia, éxito sobre 10 optimizables, medianas y medias con `AuditResult` sintéticos;
  - expectativa incumplida -> `passed=False`; expectativas ausentes -> regla Fase 4;
  - `report_to_dict` es JSON-safe (sin `Decimal`).
- [ ] **T2 — Tests de integración CLI.** Crear `tests/integration/test_cli_eval.py` con `CliRunner`, sandbox real y `pytest.mark.django_db`:
  - `--provider fake` con dataset real: exit `0`, `total=18`, `passed=18`, `failed=0`, `metrics` presente, 18 entradas en `cases`;
  - mismo comando sin `--dataset` (default del repo): exit `0`, 18/18;
  - sin `PGOPTIMA_LLM_API_KEY`, con `PGOPTIMA_LLM_BASE_URL=http://127.0.0.1:9/v1` y `httpx.Client.send`/`AsyncClient.send` parcheados para fallar: exit `0`, sin llamada de red;
  - `--provider openai` sin key: exit `2`, stderr saneado (sin `sk-`, `postgresql://`, `sandbox_ro`, `sandbox_ddl`);
  - dataset inválido: exit `2`; proveedor inválido: exit `2`;
  - tras la evaluación no queda ningún índice del benchmark en `pg_indexes` (prueba de `ROLLBACK`);
  - los tests de Fase 4 (`tests/integration/test_cli.py`) siguen pasando sin cambios.
- [ ] **T3 — Ejecutar Gate 1.** `uv run pytest tests/unit/test_eval_runner.py tests/integration/test_cli_eval.py -v`. Registrar el fallo RED exacto (import ausente/aserción), sin implementar código de producción. Si un test contradice la spec, devolver `SPEC_CONFLICT`; no editarlo.
- [ ] **T4 — Commit `test:`.** Commit únicamente de los dos archivos de test con `test: add phase 5 eval contract tests`.

### Implementación — GREEN (commit `feat:`)

- [ ] **T5 — Dataset.** Crear `evals/dataset/benchmark_queries.json` con los 18 casos de §B. Calibrar cada caso contra `sandbox_db` (200k `orders`) y congelar `candidate_sql`/índices/usage. Verificar que cada caso optimizable supera de verdad el umbral (buffers ≥20 % o tiempo ≥25 %, sin empeorar la otra métrica >5 %). Si un caso no llega, cambiar el SQL/candidata/índice con evidencia; nunca el umbral.
- [ ] **T6 — Runner.** Crear `src/pg_optima/evals/{__init__.py,runner.py}` con los modelos, `load_cases`, `build_fake_provider`, `evaluate_cases` y `report_to_dict` de §C–§D. Usar `statistics.median`, `json` y Pydantic ya instalados; sin dependencias nuevas.
- [ ] **T7 — Entrypoint.** Crear `evals/runner.py` como wrapper de una sola responsabilidad sobre `pg_optima.evals.runner` (§C). No duplicar lógica.
- [ ] **T8 — Composición.** Añadir a `src/pg_optima/composition.py` un scope de evaluación que construya `Settings`, executor y repositorio sin proveedor OpenAI (reutilizando `executor_scope`/`build_repository`). Mantener `orchestrator_scope()` y el factory de Fase 4 intactos.
- [ ] **T9 — CLI.** Extender `src/pg_optima/cli/main.py` con `--provider` y default de dataset de §E; delegar carga/reporte en el runner; preservar claves y exit codes de Fase 4; construir un fake por caso sin factory y reutilizar el orquestador OpenAI con factory.
- [ ] **T10 — Calibración y reporte.** Ejecutar el dataset completo con `--provider fake` tres veces; congelar `evals/report.json` cuando coincidan todos los campos deterministas (estados, rutas, tokens, coste, buffers) y documentar el rango de las medianas de tiempo.
- [ ] **T11 — Commit `feat:`.** Commit de dataset, runner, entrypoint, composición, CLI y tests ya existentes sin modificarlos, con `feat: add phase 5 evaluation suite`.

### Gate 2 — verificación final y documentación (commit `docs:`)

- [ ] **T12 — Ejecutar la compuerta completa** de la sección siguiente. Corregir solo código de producción; prohibido editar tests, snapshots o fixtures.
- [ ] **T13 — ADRs y README.** Crear los 3 ADRs y reescribir `README.md` de §F con las métricas del runner. Si `evals/report.json` está commiteado, la tabla del README debe copiar exactamente sus valores; si no, citar el comando y la salida usada.
- [ ] **T14 — Re-verificar métricas y documentos.** Repetir `--provider fake` y comprobar que la tabla del README coincide con `evals/report.json`/salida del runner en `total`, `passed`, `failed`, routing, equivalencia, éxito de optimización y medianas. Registrar el comando y el diff.
- [ ] **T15 — Commit `docs:`.** Commit de `docs/adr/001..003`, `README.md` y, si aplica, `evals/report.json`, con `docs: add phase 5 ADRs and portfolio README`.
- [ ] **T16 — Cierre.** Reportar hash de cada commit, `git status --short` limpio y evidencia de Gate 2. No `push`, no `merge`.

---

## Compuerta de verificación (Fase 5)

Ejecutar desde la raíz del repositorio, con `sandbox_db` y `app_db` levantados (`docker compose up -d --wait`).

```bash
# 1. Evaluación fake: exit 0 y 18/18, sin API key y con red inalcanzable
env -u PGOPTIMA_LLM_API_KEY \
  PGOPTIMA_LLM_BASE_URL=http://127.0.0.1:9/v1 \
  uv run pg-optima eval --dataset evals/dataset/benchmark_queries.json --provider fake
# Esperado: exit 0; "total": 18, "passed": 18, "failed": 0

# 2. Suite completa con cobertura mínima
uv run pytest --cov=pg_optima --cov-fail-under=90

# 3. Calidad estática
uv run ruff check .
uv run ruff format --check .
uv run ty check

# 4. Hooks y seguridad
uv run prek run --all-files
uvx bandit -r src

# 5. Migraciones
uv run python manage.py makemigrations --check --dry-run
```

Verificaciones adicionales obligatorias:
- `uv run pytest tests/unit/test_eval_runner.py tests/integration/test_cli_eval.py -v` en verde.
- `uv run pytest tests/integration/test_cli.py -v` sigue en verde (compatibilidad Fase 4).
- Salida fake: `total=18`, `passed=18`, `failed=0`; `metrics.route_accuracy=100.0`; `metrics.status_accuracy=100.0`; `metrics.semantic_equivalence_rate=100.0`; `metrics.optimization_success_rate=100.0`; 18 elementos en `cases`.
- Prueba de no-red: el test de integración parchea `httpx.Client.send` y `httpx.AsyncClient.send` para lanzar; el comando fake termina en `0`. La ejecución manual con `PGOPTIMA_LLM_BASE_URL=http://127.0.0.1:9/v1` y sin key también termina en `0`.
- Prueba de no-persistencia de índices: `SELECT indexname FROM pg_indexes WHERE schemaname='public' AND indexname LIKE 'idx_bench_%'` devuelve 0 filas tras la evaluación.
- Métricas del README: comparar la tabla con `evals/report.json` o con la salida JSON del comando anterior. Si el reporte está commiteado, `jq -S . evals/report.json` y la ejecución deben coincidir en los campos deterministas; las medianas de tiempo pueden variar por hardware y deben redondearse igual que en el README.
- `docker compose up -d --wait` deja `sandbox_db` con `SELECT count(*) FROM orders` = `200000`; si no, el dataset no es válido.

Si Docker no está disponible, la suite de integración no puede ejecutarse: reportar `BLOCKED` con la salida exacta; no declarar PASS sin evidencia.

---

## Riesgos y supuestos

- **Datos del sandbox:** el dataset asume el seed determinista de Fase 0 (`orders` = 200k, `order_items` = 600k). Cambiar `sandbox/init/03-seed.sql` invalida candidatas y métricas; recalibrar o no tocar el seed.
- **Umbrales reales:** el oráculo exige reducción de buffers ≥20 % o de tiempo ≥25 %, sin empeorar la otra métrica >5 %. Los casos deben tener margen; no se relajan umbrales para que pasen. Los traps deben devolver `NO_IMPROVEMENT_FOUND`, no `PARTIAL_IMPROVEMENT`.
- **Índices y ROLLBACK:** todo `CREATE INDEX` de benchmark se ejecuta dentro de una transacción con `ROLLBACK` en `finally`; el test de integración verifica que no persiste. Nunca `COMMIT`, nunca `CONCURRENTLY`.
- **Ruido de tiempos:** `EXPLAIN ANALYZE` depende de caché y hardware. Las medianas de buffers son más estables que las de tiempo; el README redondea y `evals/report.json` documenta el rango observado en tres ejecuciones.
- **Compatibilidad Fase 4:** `eval` sin `--provider` debe seguir funcionando con el factory inyectado y con datasets antiguos. Default `openai`; el camino fake es explícito.
- **Cobertura:** el nuevo paquete `pg_optima.evals` entra en `--cov=pg_optima`; los tests unitarios deben cubrir sus ramas de error para no bajar del 90 % global.
- **Coste/tiempo:** la evaluación completa fake no debe superar el timeout global por ejecución (90 s) ni el presupuesto (`16000` tokens, `0.15` USD). El fake usa usage fijo y coste pequeño; los traps agotan 3 iteraciones.
- **Dependencias:** no se añaden; `statistics`, `json`, `pathlib`, Pydantic, Typer y httpx ya están instalados.
- **Documentación:** los ADRs no sustituyen a `docs/04-decisions.md`; lo referencian. El README no debe prometer disponibilidad de API externa ni métricas de un LLM real.

---

## Secuencia de commits

Sin `push`, sin `merge`, sin reescribir historia. Orden exacto:

1. `docs: add phase 5 implementation plan` — este archivo.
2. `test: add phase 5 eval contract tests` — solo `tests/unit/test_eval_runner.py` y `tests/integration/test_cli_eval.py`, en RED.
3. `feat: add phase 5 evaluation suite` — dataset, runner, entrypoint, composición, CLI.
4. `docs: add phase 5 ADRs and portfolio README` — `docs/adr/001..003`, `README.md`, `evals/report.json` y este plan.

Cada commit debe dejar el árbol consistente (sin archivos temporales, sin `.coverage` ni reportes fuera de `evals/`). El commit final se reporta con hash y `git status --short` vacío.
