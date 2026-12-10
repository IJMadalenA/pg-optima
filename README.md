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
