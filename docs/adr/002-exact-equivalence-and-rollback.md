# ADR 002: Equivalencia exacta y rollback obligatorio en el sandbox

- **Estado:** Accepted
- **Fecha:** 2026-12-10

## Contexto

Una candidata más rápida no es una optimización si cambia el resultado. Además, probar índices
en `sandbox_db` no debe alterar el estado del sandbox ni dejar índices persistentes. Se necesitan
garantías verificables, no comparaciones aproximadas.

## Decisión

**Equivalencia.** La compuerta 3 compara multiconjuntos en PostgreSQL con `EXCEPT ALL`
bidireccional: `missing_in_cand` y `extra_in_cand` deben ser ambos cero. Si la consulta original
tiene `ORDER BY` de nivel superior, se añade una verificación posicional con `ROW_NUMBER()` sobre
ambas CTEs y el mismo `EXCEPT ALL` bidireccional, de modo que el orden también debe coincidir.
Antes de comparar se valida que los esquemas de columnas sean compatibles (`SCHEMA_MISMATCH`).
La comparación se limita con `max_equivalence_rows` (100000 por defecto); si se supera, el
resultado es no equivalente con `MAX_EQUIVALENCE_ROWS_EXCEEDED` y no se materializan conjuntos
mayores. Un `LIMIT` sin `ORDER BY` determinista produce la advertencia
`NON_DETERMINISTIC_ORDER`, pero la equivalencia sigue siendo exacta (`missing_in_cand = 0` y
`extra_in_cand = 0`); nunca se acepta solo por recuento de filas.

**Rollback.** Los índices propuestos solo se crean en la ruta `INDEX_ADVISORY`, dentro de una
transacción con `BEGIN`, `CREATE INDEX`, `ANALYZE` de las tablas afectadas, equivalencia y
`EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`. El bloque `finally` ejecuta siempre `rollback()`.
Nunca se ejecuta `COMMIT`. `CONCURRENTLY` está prohibido porque no puede ejecutarse dentro de
una transacción. El test de integración comprueba que `pg_indexes` no cambia tras la evaluación.

## Alcance local aceptado

Los riesgos C1 (sin autenticación ni rate limit), C2 (loopback sin TLS), C3 (`feedback_detail`
crudo hacia el LLM) y C8 (sin hardening de errores para producción) se aceptan únicamente para
ejecución local/loopback. No expongas la API ni uses datos reales sin añadir autenticación, TLS
y errores sanitizados.

## Consecuencias

- Ninguna optimización se acepta sin prueba exacta de resultados y orden.
- El sandbox queda idempotente: los índices temporales desaparecen aunque falle la medición.
- La verificación posicional consume más memoria y tiempo en consultas grandes; el límite de
  filas acota ese coste.
- `EXCEPT ALL` requiere tipos comparables entre columnas. Diferencias legítimas de esquema se
  reportan como `SCHEMA_MISMATCH`, no como equivalencia.

## Referencias

- `docs/01-spec.md` §3 (Patrón C, compuertas 3 y 4).
- `docs/02-architecture.md` §5 y §6.
- `docs/04-decisions.md` (ADR-001 y ADR-003; este ADR no los sustituye).
- `src/pg_optima/infra/postgres/sandbox.py`, `tests/integration/test_equivalence_oracle.py`.
