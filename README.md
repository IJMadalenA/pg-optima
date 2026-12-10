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

Tras cambiar `sandbox/init/` o el healthcheck de `sandbox_db`, recrea los volúmenes:

```bash
docker compose down -v
docker compose up -d --build
```

`down -v` borra `app_db_data` y `sandbox_db_data`: se pierden los datos de ambas
bases. `app_db` se reconstruye con las migraciones Django al arrancar `app` y
`sandbox_db` con el seed determinista. El contenedor `sandbox_db` solo pasa a
`healthy` cuando existe `seed_complete`, que se crea al final del seed.

Especificación y arquitectura en `docs/`. Plan de fases en `docs/03-implementation-plan.md`.

## Seguridad

```bash
uvx bandit -r src
uv run --with pip-audit pip-audit
```

Las credenciales, `DEBUG=true` y `SECRET_KEY` de este repositorio son solo para el
stack local. Los puertos están bindeados a `127.0.0.1`.
