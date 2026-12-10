# pg-optima

Motor determinista de auditoría y optimización de consultas SQL para PostgreSQL.
Una optimización solo se acepta si demuestra equivalencia semántica exacta y
reducción de coste medida con `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`.

## Arranque

```bash
cp .env.example .env
uv sync
uv run prek install
docker compose up -d --wait
uv run pytest
```

Tras cambiar `sandbox/init/`, recrea el volumen para reaplicar roles y seed:
`docker compose down -v && docker compose up -d --wait`.

Especificación y arquitectura en `docs/`. Plan de fases en `docs/03-implementation-plan.md`.

## Seguridad

```bash
uvx bandit -r src
uv run --with pip-audit pip-audit
```

Las credenciales, `DEBUG=true` y `SECRET_KEY` de este repositorio son solo para el
stack local. Los puertos están bindeados a `127.0.0.1`.
