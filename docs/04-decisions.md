# Registro de decisiones (ADR)

## ADR-001: Criterio de tabla grande con `actual_rows`

El cortocircuito `TRIVIAL_PASS` evalúa `Seq Scan` sobre tablas con `actual_rows > 10000`.
`reltuples` no está disponible en la salida de `EXPLAIN`, así que se usan las filas reales
del nodo del plan.

## ADR-002: Contrato único `GuardResult`

La validación de SQL de entrada y la de índices propuestos comparten `GuardResult`.
La validación de índices deja `tables` y los flags en sus valores por defecto.

## ADR-003: `UNRECOVERABLE_ERROR` en `AuditStatus`

Se añade `UNRECOVERABLE_ERROR` a `AuditStatus` para errores de infraestructura o timeout
persistente, tal como exige la spec. `FAILED` se mantiene para el resto de fallos.

## ADR-004: Assets locales de documentación

Los assets estáticos de docs se sirven con `serve` incondicional y devuelven 404 fuera de `DEBUG`.
El HTML de `/api/v1/docs` y `/api/v1/openapi.json` sigue disponible; si se despliega fuera de
local, hay que deshabilitar `docs_url` o servir los estáticos con un proxy.

## ADR-005: Identidad de tablas con `TableRef`

La validación usa identidad `(schema, name)`: esquema vacío equivale a `public`, los
identificadores sin comillas se normalizan a minúsculas y los entrecomillados se conservan
exactos. `pg_catalog` e `information_schema` están prohibidos como destino de índices. Se
mantiene `tables` (nombres ordenados y deduplicados) por compatibilidad e introspección, y
`table_refs` expone la identidad completa.
