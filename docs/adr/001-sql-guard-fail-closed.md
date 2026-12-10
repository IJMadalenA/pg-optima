# ADR 001: Compuerta SQL fail-closed con AST de sqlglot

- **Estado:** Accepted
- **Fecha:** 2026-12-10

## Contexto

La entrada de `pg-optima` es SQL arbitrario. Ejecutarlo o enviarlo a un LLM antes de validarlo
expone el sandbox a DML/DDL, sentencias múltiples, funciones de sistema y errores de sintaxis.
La spec exige rechazar esos casos como `REJECTED_UNSAFE` sin gastar tokens.

## Decisión

Toda entrada pasa por `validate_input_sql` (`src/pg_optima/core/sql_guard.py`), una compuerta
determinista basada en el AST de `sqlglot` con dialecto `postgres`, antes de medir o llamar al
LLM. La compuerta es fail-closed:

- Acepta una única sentencia raíz `SELECT` o una operación de conjuntos (`WITH ... SELECT`).
- Rechaza múltiples sentencias, raíces que no sean `SELECT`, `SELECT INTO`, cláusulas de bloqueo
  de filas y errores de parseo.
- Rechaza DML/DDL embebido o como raíz (`INSERT`, `UPDATE`, `DELETE`, `MERGE`).
- Rechaza las funciones prohibidas `pg_sleep`, `pg_read_file`, `pg_terminate_backend`, `dblink`,
  `lo_import` y `lo_export`.
- Un rechazo termina el flujo con `REJECTED_UNSAFE`/`POLICY_VIOLATION` o `SYNTAX_ERROR`; no se
  ejecuta `EXPLAIN`, no se persiste una auditoría optimizable y no se consume ningún token.

La validación de índices propuestos reutiliza el mismo enfoque: una única sentencia
`CREATE [UNIQUE] INDEX`, tablas conocidas, sin `CONCURRENTLY`, `IF NOT EXISTS` ni funciones.

## Consecuencias

- La superficie de ataque se reduce antes de tocar PostgreSQL o la red.
- Los rechazos son baratos y deterministas; el corpus de seguridad demuestra cero uso de LLM.
- `sqlglot` se convierte en dependencia crítica de seguridad: sus actualizaciones requieren
  revisar el contrato y los tests de la compuerta.
- Un SQL válido para PostgreSQL pero no representable por `sqlglot` se rechaza. Es el precio
  aceptado de un fallo cerrado y comprobable.

## Referencias

- `docs/01-spec.md` §3 (Patrón A, Nivel 1) y §5.2.
- `docs/02-architecture.md` §2 y §4.
- `docs/04-decisions.md` (ADR-002, contrato `GuardResult`; este ADR no lo sustituye).
- `src/pg_optima/core/sql_guard.py`, `tests/unit/test_sql_guard.py`.
