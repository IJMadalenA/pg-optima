# ADR 003: Proveedor fake determinista para evaluaciones y presupuesto

- **Estado:** Accepted
- **Fecha:** 2026-12-10

## Contexto

La suite de evaluaciones debe ejecutarse en CI y en un portátil sin API key, sin red y con
resultados reproducibles. A la vez, el camino real de OpenAI debe seguir disponible y opt-in.
Mezclar ambos caminos en la misma ruta de configuración haría que el coste y los tokens
dependieran de servicios externos.

## Decisión

`pg-optima eval --provider fake` lee el bloque `fake` de cada caso del dataset
(`route`, `diagnosis`, `candidate_sql`, `proposed_indexes`, `usage`), construye un
`FakeLLMProvider` por caso y usa el mismo orquestador, sandbox y oráculo que el camino real.
No lee `PGOPTIMA_LLM_API_KEY`, no construye `httpx`, no abre red y no requiere configuración
externa. El `usage` sintético es explícito y alimenta las mismas comprobaciones de tokens y
coste del presupuesto (`max_tokens_per_run`, `max_cost_usd`), por lo que el informe refleja
el consumo real del motor.

`--provider openai` conserva el comportamiento anterior a Fase 5: es el valor por defecto y
reutiliza `orchestrator_scope()` y el proveedor compatible con OpenAI. El camino fake es
explícito y no altera la API ni los contratos del orquestador.

Las métricas fake miden el motor, el corpus y la calibración del sandbox; no miden la calidad
de un LLM real. El README y cualquier comparación deben declararlo.

## Consecuencias

- Tres ejecuciones consecutivas son reproducibles en rutas, estados, tokens y coste; solo
  varían las medianas de tiempo por caché y hardware.
- No hay secretos ni rutas absolutas en `evals/report.json`.
- Un dataset fake incompleto falla con exit `2` en lugar de degradar silenciosamente.
- La calidad de prompts y modelos reales queda fuera de esta suite hasta que exista un
  benchmark con proveedor real y presupuesto controlado.

## Referencias

- `docs/01-spec.md` §2 y §5.7.
- `docs/02-architecture.md` §7 y §8.
- `docs/04-decisions.md` (ADR-004 no relacionado; este ADR no sustituye ninguno).
- `src/pg_optima/evals/runner.py`, `src/pg_optima/cli/main.py`, `evals/dataset/benchmark_queries.json`.
