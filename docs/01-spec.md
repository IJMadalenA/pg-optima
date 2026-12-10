# Especificación Funcional y Técnica: `pg-optima`

## 1. Propósito del sistema
`pg-optima` es un motor de auditoría, diagnóstico y optimización de consultas SQL para PostgreSQL. Recibe una consulta SQL dirigida contra un esquema conocido, clasifica su complejidad, extrae metadatos reales del catálogo de PostgreSQL, genera propuestas de optimización tipadas y valida cada candidata mediante un **oráculo determinista** ejecutado en una instancia aislada de PostgreSQL (`sandbox_db`).

Una optimización solo se acepta si demuestra empíricamente dos invariantes obligatorias:
1. **Equivalencia semántica exacta** respecto a la consulta original.
2. **Reducción verificable de coste** medida con `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`.

---

## 2. Alcance y no-objetivos

### Dentro de alcance (v1.0)
- Consultas de lectura PostgreSQL (`SELECT`, `WITH ... SELECT`, subconsultas, agregaciones, `JOIN`, funciones de ventana).
- Enrutamiento híbrido (compuerta determinista por AST + clasificador ligero).
- Encadenamiento estructurado de contexto, diagnóstico y síntesis SQL.
- Bucle de optimización iterativo validado con `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` y verificación de equivalencia en `sandbox_db`.
- Recomendación opcional de índices (`CREATE INDEX`) validada dentro de transacciones con `ROLLBACK` obligatorio en `sandbox_db`.
- API HTTP síncrona/asíncrona con Django + Django-Ninja y CLI ejecutable por terminal.
- Persistencia completa del historial de ejecuciones, iteraciones, métricas de tokens, latencia y planes JSON en `app_db`.
- Suite determinista de tests (unitarios + integración con proveedor LLM simulado) y suite reproducible de evaluaciones (`evals`) sobre un corpus SQL con antipatrones reales.

### Fuera de alcance (YAGNI)
- Ejecución directa contra bases de datos de producción.
- Optimización de sentencias `INSERT`, `UPDATE`, `DELETE`, `MERGE` o DDL destructivo.
- Modificación de parámetros globales de PostgreSQL (`postgresql.conf`).
- Interfaz gráfica frontend compleja (la interacción es API REST + OpenAPI de Django-Ninja + CLI).
- Frameworks agénticos de terceros (LangChain, LangGraph, CrewAI). Toda la orquestación se implementa en Python explícito y tipado.

---

## 3. Patrones agénticos implementados

### Patrón A: Routing (Enrutamiento en dos niveles)
Evita gastar tokens en consultas inválidas, peligrosas o ya óptimas.

1. **Nivel 1 — Compuerta determinista (sin LLM, usando `sqlglot`):**
   - Parsea la entrada con dialecto `postgres`.
   - Rechaza inmediatamente (`REJECTED_UNSAFE`) si:
     - Hay más de una sentencia SQL.
     - La sentencia raíz no es un `SELECT` válido (o `WITH` cuyo cuerpo sea `SELECT`).
     - Contiene llamadas a funciones prohibidas (`pg_sleep` y variantes, `pg_read_file`, `pg_read_binary_file`, `pg_ls_dir`, `pg_stat_file`, `pg_terminate_backend`, `pg_cancel_backend`, `pg_reload_conf`, `pg_rotate_logfile`, `dblink` y variantes, `lo_import`, `lo_export`, helpers XML `query_to_xml`/`table_to_xml`/`schema_to_xml`/`database_to_xml`/`cursor_to_xml` y sus variantes, `ts_stat`, bloqueos advisory y helpers que ejecutan SQL en string como `setval`, `nextval`, `set_config`, `COPY`).
     - Hay error de sintaxis SQL.
   - Ejecuta la medición base en `sandbox_db` (`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`).
   - Cortocircuita como `TRIVIAL_PASS` (cero llamadas a LLM) si el plan base cumple simultáneamente:
     - `execution_time_ms <= 5.0`
     - `total_buffer_blocks <= 50` (`shared_hit + shared_read + temp_read + temp_written`)
     - Sin nodos `Seq Scan` sobre tablas con `actual_rows > 10000` (`reltuples` no está disponible en `EXPLAIN`; el criterio implementado usa las filas reales del nodo).

2. **Nivel 2 — Clasificador ligero (modelo económico/rápido):**
   - Clasifica las consultas que superan el Nivel 1 en una de dos rutas operativas:
     - `REWRITE_ONLY`: El problema radica en la estructura SQL (predicados no *sargables*, subconsultas correlacionadas, `SELECT *`, `OR` bloqueando índices, CTEs innecesarias, `DISTINCT` redundante). No se permiten nuevos índices.
     - `INDEX_ADVISORY`: La consulta es estructuralmente sana o requiere además índices compuestos, parciales o *covering* (`INCLUDE`) para eliminar lecturas masivas. Se permite proponer hasta 2 sentencias `CREATE INDEX`.

---

### Patrón B: Prompt Chaining (Encadenamiento determinista + LLM)
El flujo de optimización nunca envía la consulta en crudo a un prompt monolítico. Ejecuta tres pasos encadenados con contratos Pydantic estrictos:

1. **Paso 1 — Extracción determinista de esquema (código puro, sin LLM):**
   - Extrae del AST (`sqlglot`) las tablas referenciadas.
   - Consulta los catálogos de `sandbox_db` (`pg_class`, `pg_attribute`, `pg_index`, `pg_indexes`, `pg_stats`) exclusivamente para dichas tablas: columnas, tipos, cardinalidad estimada (`reltuples`), tamaño en disco, índices existentes y estadísticas de selectividad (`n_distinct`, `null_frac`).
   - Serializa un `SchemaSnapshot` compacto para no contaminar la ventana de contexto con tablas irrelevantes.

2. **Paso 2 — Diagnóstico estructurado (LLM):**
   - Entrada: SQL original + `SchemaSnapshot` + resumen normalizado del plan `EXPLAIN` base.
   - Salida obligatoria (`DiagnosticReport`): lista tipada de cuellos de botella reales vinculados a nodos del plan (`Seq Scan`, `Sort` en disco, `Nested Loop` con sobreestimación de filas, filtros descartando >80% de filas leídas) e hipótesis de mejora.

3. **Paso 3 — Síntesis de candidata (LLM):**
   - Entrada: SQL original + `SchemaSnapshot` + `DiagnosticReport` + política de ruta (`REWRITE_ONLY` o `INDEX_ADVISORY`) + feedback de iteraciones previas (si aplica).
   - Salida obligatoria (`OptimizationCandidate`): consulta SQL reescrita, lista opcional de sentencias `CREATE INDEX` (vacía si la ruta es `REWRITE_ONLY`), justificación técnica breve y cambios esperados en el plan.

---

### Patrón C: Evaluator-Optimizer (Oráculo determinista en PostgreSQL)
La salida del Paso 3 pasa por un bucle cerrado de verificación empírica hasta `max_iterations` (por defecto `3`, máximo absoluto configurable `5`).

Cada iteración ejecuta cuatro compuertas en orden estricto (fallo rápido):

1. **Compuerta 1 — Validación AST y política de ruta (`sqlglot`):**
   - Verifica que `candidate_sql` sea una única sentencia `SELECT` válida en dialecto `postgres`.
   - Si existen sentencias `proposed_indexes`:
     - Si la ruta es `REWRITE_ONLY` -> fallo inmediato (`POLICY_VIOLATION`).
     - Si la ruta es `INDEX_ADVISORY` -> máximo 2 sentencias, cada una debe parsearse estrictamente como `CREATE [UNIQUE] INDEX` sobre tablas existentes en `SchemaSnapshot`, sin cláusula `CONCURRENTLY` (incompatible con transacciones) ni funciones arbitrarias.

2. **Compuerta 2 — Ejecución aislada y validación sintáctica/runtime en `sandbox_db`:**
   - En `REWRITE_ONLY`: transacción con `SET TRANSACTION READ ONLY` y `SET LOCAL statement_timeout = '5000ms'`.
   - En `INDEX_ADVISORY`: transacción explícita `BEGIN` -> `SET LOCAL statement_timeout = '10000ms'` -> creación de índices propuestos -> `ANALYZE` sobre tablas afectadas -> ejecución de pruebas -> `ROLLBACK` obligatorio en bloque `finally`. Jamás se ejecuta `COMMIT`.

3. **Compuerta 3 — Equivalencia semántica exacta:**
   - **Caso A (consulta sin `ORDER BY` de nivel superior):**
     Ejecuta verificación bidireccional de multiconjuntos directamente en PostgreSQL:
     ```sql
     WITH orig AS (<original_sql>),
          cand AS (<candidate_sql>)
     SELECT 'missing_in_cand' AS diff_type, COUNT(*) AS cnt
     FROM (SELECT * FROM orig EXCEPT ALL SELECT * FROM cand) m
     UNION ALL
     SELECT 'extra_in_cand' AS diff_type, COUNT(*) AS cnt
     FROM (SELECT * FROM cand EXCEPT ALL SELECT * FROM orig) e;
     ```
     La equivalencia solo pasa si `missing_in_cand = 0` y `extra_in_cand = 0`. Si los esquemas de columnas no coinciden en número o tipos compatibles, PostgreSQL devuelve error de tipo que se captura como `SCHEMA_MISMATCH`.
   - **Caso B (consulta con `ORDER BY` de nivel superior):**
     Además de validar equivalencia de multiconjunto, verifica equivalencia posicional estricta comparando hashes SHA-256 incrementales fila a fila (o `ROW_NUMBER()` sobre ambas CTEs) hasta un límite de seguridad de filas (`max_equivalence_rows = 100000`). Si existe `LIMIT` sin `ORDER BY` determinista en la consulta original, se marca advertencia explícita (`NON_DETERMINISTIC_ORDER`), pero la equivalencia sigue siendo exacta: se exigen `missing_in_cand = 0` y `extra_in_cand = 0`, nunca se acepta por recuento de filas. En la ruta `INDEX_ADVISORY`, tras crear los índices y ejecutar `ANALYZE`, la conexión cambia a `SET LOCAL ROLE sandbox_ro` antes de medir y comparar.

4. **Compuerta 4 — Verificación de mejora de rendimiento:**
   - Ejecuta 1 corrida de calentamiento (*warm-up*, descartada) y 3 corridas medidas de `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` tanto para la línea base (al inicio) como para la candidata.
   - Calcula la mediana de:
     - `execution_time_ms`
     - `total_buffer_blocks = shared_hit_blocks + shared_read_blocks + temp_read_blocks + temp_written_blocks`
   - **Criterio de aceptación (`ACCEPTED`):**
     La candidata se acepta si y solo si cumple equivalencia semántica Y cumple al menos una de estas mejoras:
     - Reducción de `total_buffer_blocks >= 20%` (sin empeorar `execution_time_ms` más de un `5%`), O
     - Reducción de `execution_time_ms >= 25%` (sin empeorar `total_buffer_blocks` más de un `5%`).

5. **Realimentación estructurada (`EvaluationFeedback`):**
   - Si cualquiera de las 4 compuertas falla, se construye un objeto compacto con el código de fallo (`SYNTAX_ERROR`, `RUNTIME_ERROR`, `POLICY_VIOLATION`, `SEMANTIC_MISMATCH`, `INSUFFICIENT_GAIN`), mensaje exacto de PostgreSQL o diferencia de filas/métricas y el nuevo resumen del plan `EXPLAIN`.
   - Se inyecta en la siguiente iteración del Paso 3 (manteniendo historial acotado de intentos fallidos para evitar ciclos repetitivos).

6. **Criterio de parada y selección final:**
   - El bucle termina al cumplirse cualquiera de las siguientes condiciones:
     - `ACCEPTED`: candidata supera todas las compuertas.
     - `MAX_ITERATIONS_REACHED`: se agotaron los intentos.
     - `BUDGET_EXCEEDED`: consumo acumulado de tokens o coste estimado supera el presupuesto de la ejecución.
     - `UNRECOVERABLE_ERROR`: error de infraestructura o timeout persistente.
   - Si no hubo `ACCEPTED` pero alguna iteración fue semánticamente equivalente y superó a la línea base (aunque por debajo del umbral del 20%/25%), se devuelve con estado `PARTIAL_IMPROVEMENT` señalando la mejor candidata válida; de lo contrario, `NO_IMPROVEMENT_FOUND` conservando la consulta original intacta.

---

## 4. Requisitos no funcionales y guardrails de producción

| Dimensión | Requisito obligatorio |
| :--- | :--- |
| **Presupuesto por ejecución** | Límite configurable de tokens (`max_tokens_per_run`, default `16000`) y coste máximo USD (`max_cost_usd`, default `0.15`). Verificación antes de cada llamada al LLM. |
| **Timeouts** | Timeout HTTP por llamada LLM (`30s`), timeout por sentencia en `sandbox_db` (`5s` lectura / `10s` índice temporal), timeout global por ejecución (`90s`). |
| **Seguridad en sandbox** | Contenedor PostgreSQL dedicado, sin acceso de red hacia `app_db`, usuario no superusuario (`sandbox_ro` y `sandbox_ddl`), `EXECUTE` revocado sobre helpers peligrosos de `pg_catalog` para `PUBLIC`, `sandbox_ro` y `sandbox_ddl`, `sandbox_ddl` miembro de `sandbox_ro` con `WITH INHERIT FALSE`, `ROLLBACK` forzado en toda transacción de evaluación, prohibición estricta de `COMMIT`. |
| **Trazabilidad** | Logs estructurados en JSON con `run_id`, `iteration`, `stage`, `model`, `prompt_tokens`, `completion_tokens`, `latency_ms` y `status`. |
| **Reproducibilidad** | Cero dependencia de APIs externas para pasar `pytest`. Todas las pruebas unitarias e integración usan `FakeLLMProvider` determinista y `sandbox_db` real en Docker. |
| **Calidad de código** | `ruff check`, `ruff format --check` y `ty check` con cero errores y cero warnings ignorados sin justificación explícita. Cobertura mínima de tests: `>= 90%` en `core/` y `features/`. |

---

## 5. Criterios de aceptación (Definition of Done)
El proyecto se considera terminado cuando:
1. `docker compose up -d` levanta `app_db`, `sandbox_db` (con seed reproducible de volumen realista: >= 200k filas distribuidas en un esquema e-commerce/financiero) y la API Django-Ninja sin intervención manual.
2. El endpoint `POST /api/v1/audits` y el comando CLI `uv run pg-optima audit --sql "..."` ejecutan el flujo completo y persisten trazas y resultados en `app_db`.
3. `GET /api/v1/audits/{run_id}` devuelve el estado completo: ruta tomada, métricas base, historial de iteraciones, motivo de aceptación/rechazo, SQL final, índices sugeridos, tokens y coste.
4. Una consulta destructiva (`DROP TABLE`, `DELETE`, multi-sentencia) es rechazada en Nivel 1 con `0` tokens consumidos.
5. Una consulta trivial (`SELECT * FROM customers WHERE id = 42`) finaliza como `TRIVIAL_PASS` con `0` tokens consumidos.
6. Una candidata semánticamente incorrecta devuelta por el LLM es detectada y rechazada por la Compuerta 3, provocando una iteración correctiva verificable en tests.
7. La suite de evaluaciones (`evals/`) corre sobre al menos 15 casos SQL con antipatrones reales y genera un informe JSON/Markdown con tasa de éxito, equivalencia semántica (objetivo: 100 % en aceptadas), reducción mediana de buffers, latencia y coste por caso.