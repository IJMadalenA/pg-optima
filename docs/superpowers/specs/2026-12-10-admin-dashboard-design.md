# Panel de administración local — Diseño

**Estado:** propuesto, pendiente de revisión del usuario
**Fecha:** 2026-12-10
**Ámbito:** `pg-optima`, operador único, entorno local
**Dependencia nueva:** `django-unfold==0.112.0`

## 1. Problema y objetivo

Hoy los resultados de una auditoría viven en `app_db` (`AuditRun` y
`AuditIteration`) y solo se consultan por API JSON, Swagger, CLI o logs. No
existe una vista operativa para responder preguntas básicas:

- ¿Qué auditorías se ejecutaron y con qué resultado?
- ¿Qué consulta era lenta y qué candidata se aceptó?
- ¿Por qué falló una iteración?
- ¿Cómo está el sandbox y qué esquema tiene?
- ¿Qué modelos, presupuesto y timeouts están activos?

El objetivo es un panel local para un único operador que visualice hallazgos,
errores, estado, gráficos y esquema, y permita editar la configuración no
secreta del sistema. No es un producto multiusuario ni una API pública.

## 2. Alcance

### Dentro del alcance

- Django Admin con tema Unfold en `/admin/`.
- Dashboard server-rendered en `/dashboard/`, con el mismo shell visual de
  Unfold.
- Listado y detalle de auditorías, diff SQL, métricas y timeline de iteraciones.
- Vista de errores persistidos.
- Estado del sistema y gráficos agregados.
- Navegador de esquema con tablas, columnas, índices, claves foráneas y ERD
  Mermaid.
- Configuración no secreta en base de datos: modelos, presupuesto, timeouts y
  base URL del proveedor.
- Login staff, CSRF, sesiones y protección de todas las vistas.

### Fuera del alcance

- Multiusuario, roles por equipo, multi-tenant o registro público.
- SPA, React/Vue o frontend separado.
- Visor de logs del contenedor o de stdout.
- Ejecución de auditorías desde el panel (se sigue usando API/CLI).
- Guardar la API key en la base de datos o editarla desde la UI.
- Despliegue público, TLS, MFA o rate limiting.
- Cambiar el motor de auditoría, el sandbox o el oráculo de equivalencia.

## 3. Usuario y operación

Un solo operador técnico, en la misma máquina, con acceso por
`http://127.0.0.1:8000/`. El operador crea un superusuario con
`python manage.py createsuperuser` y entra por `/admin/login/`. El panel no
tiene registro ni recuperación de contraseña.

La API sigue sin autenticación y expuesta solo en loopback. El panel no cambia
ese contrato; si en el futuro se expone la API, se debe cerrar C1 (auth/rate
limit), C2 (`DEBUG`), C3 (feedback crudo) y C8 (hardening/CI) antes.

## 4. Experiencia

### Navegación

- `/` redirige a `/dashboard/`.
- Sidebar Unfold con: Dashboard, Hallazgos, Errores, Esquema, Configuración y
  Admin.
- Todas las rutas salvo login exigen usuario staff autenticado.

### `/dashboard/` — resumen

- Tarjetas: salud de `app_db`, salud de `sandbox_db`, runs totales, aceptadas
  (`accepted` + `partial_improvement`), coste acumulado y tokens.
- Tendencia de los últimos 14 días: runs por día, separando aceptadas y
  fallidas.
- Distribución por estado y por ruta (`REWRITE_ONLY`/`INDEX_ADVISORY`).
- Últimas 10 runs con enlace al detalle.
- Top 5 consultas más lentas por `baseline_metrics.execution_time_ms`.
- Estado vacío: explica que aún no hay runs y muestra el comando de eval.

### `/dashboard/runs/` — hallazgos

- Filtros: estado, ruta, `failure_code`, rango de fechas y búsqueda de texto en
  SQL original.
- Orden por fecha descendente; paginación de 25.
- Columnas: fecha, estado, ruta, reducción de buffers, reducción de tiempo,
  coste, duración y enlace.
- Los filtros se reflejan en la URL para poder compartir o recargar.

### `/dashboard/runs/<uuid>/` — detalle

- SQL original y mejor SQL candidata.
- Diff unificado generado con `difflib.unified_diff`; sin ejecutar SQL.
- Tabla baseline vs mejor candidata: tiempo, buffers, filas, Seq Scan, nodos
  cuello de botella.
- Porcentajes de reducción y estado final.
- Índices propuestos, con aviso de que fueron temporales y se revirtieron.
- Timeline de iteraciones: número, ruta, explicación, equivalencia, rendimiento,
  `failure_code`, feedback y métricas de la candidata.
- Botones para copiar SQL original y candidata.
- Si el run está fallido, muestra `error_message` y el feedback persistido.

### `/dashboard/errors/` — errores

- Runs con estado `failed` o `unrecoverable_error`.
- Iteraciones con `failure_code` no vacío.
- Muestra código, mensaje saneado, feedback y enlace al run.
- No lee logs de Docker ni stdout.
- Aviso: `feedback_detail` puede contener detalles de PostgreSQL y se muestra
  solo porque el panel es local.

### `/dashboard/schema/` — esquema

- Lista de tablas públicas del sandbox, excluyendo `seed_complete`.
- Tabla seleccionada: columnas con tipo, nulabilidad y default; índices;
  claves foráneas; filas estimadas y tamaño.
- ERD Mermaid del esquema público, generado desde las claves foráneas.
- Si el sandbox no responde, muestra el error y no rompe el resto del panel.

### `/dashboard/settings/` — configuración

Formulario único con validación:

- `router_model`, `diagnosis_model`, `synthesis_model`.
- `llm_base_url`.
- `max_iterations` (1–5).
- `max_tokens_per_run`.
- `max_cost_usd`.
- `llm_timeout_s`.
- `run_timeout_s`.
- `sandbox_statement_timeout_ms`.
- `sandbox_index_timeout_ms`.

La API key no se muestra ni se edita. Un indicador muestra
`configurada`/`no configurada` leyendo `PGOPTIMA_LLM_API_KEY` del entorno.
Guardar aplica los valores al siguiente run; la página recarga y muestra los
valores efectivos.

### `/admin/` — Unfold

- `SystemSettings`: visible en modo lectura; se edita en el dashboard para no
  duplicar formularios.
- `AuditRun` y `AuditIteration`: solo lectura; sin add/change/delete.
- Usuarios y grupos: administración normal de Django.
- Listados con filtros y búsqueda de Unfold.

## 5. Arquitectura

### 5.1 Apps y configuración Django

Añadir a `INSTALLED_APPS`, en este orden:

```python
[
    "unfold",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "ninja",
    "pg_optima.features.audit_sql",
    "pg_optima.features.dashboard",
]
```

`MIDDLEWARE`:

```python
[
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
```

`TEMPLATES` mantiene `APP_DIRS=True` y añade los context processors `request`,
`auth` y `messages`.

`LOGIN_URL = "/admin/login/"` y `LOGIN_REDIRECT_URL = "/dashboard/"`.

`UNFOLD` define `SITE_TITLE`, `SITE_HEADER`, `SITE_URL`, `SHOW_HISTORY`,
`SHOW_VIEW_ON_SITE` y la navegación lateral con enlaces a las rutas del
dashboard. La configuración exacta de Unfold se documenta en el plan de
implementación.

### 5.2 Estructura de archivos

```text
src/pg_optima/features/dashboard/
├── __init__.py
├── apps.py
├── admin.py
├── forms.py
├── models.py
├── services.py
├── urls.py
├── views.py
├── migrations/
│   └── 0001_initial.py
├── templates/dashboard/
│   ├── base.html
│   ├── home.html
│   ├── run_list.html
│   ├── run_detail.html
│   ├── error_list.html
│   ├── schema.html
│   └── settings.html
└── static/dashboard/
    ├── app.css
    └── vendor/mermaid.min.js
```

Las vistas usan `admin.site.each_context(request)` y extienden
`admin/base_site.html` para heredar el shell de Unfold. No se duplica el CSS del
Admin.

### 5.3 `SystemSettings`

Modelo singleton en `features/dashboard/models.py`:

| Campo | Tipo | Default | Validación |
|---|---|---|---|
| `id` | `PositiveSmallIntegerField(primary_key=True)` | `1` | siempre 1 |
| `router_model` | `CharField(100)` | valor de `.env` | debe existir en pricing |
| `diagnosis_model` | `CharField(100)` | valor de `.env` | debe existir en pricing |
| `synthesis_model` | `CharField(100)` | valor de `.env` | debe existir en pricing |
| `llm_base_url` | `URLField` | valor de `.env` | `http`/`https` |
| `max_iterations` | `PositiveSmallIntegerField` | `3` | 1–5 |
| `max_tokens_per_run` | `PositiveIntegerField` | `16000` | ≥1 |
| `max_cost_usd` | `DecimalField(10,6)` | `0.15` | >0 |
| `llm_timeout_s` | `FloatField` | `30.0` | >0 |
| `run_timeout_s` | `PositiveIntegerField` | `90` | ≥1 |
| `sandbox_statement_timeout_ms` | `PositiveIntegerField` | `5000` | ≥1 |
| `sandbox_index_timeout_ms` | `PositiveIntegerField` | `10000` | ≥1 |
| `updated_at` | `DateTimeField(auto_now=True)` | — | — |

`save()` fuerza `id=1`. La API key no es un campo. `clean()` valida los modelos
contra `get_price()` y los rangos; un modelo desconocido se rechaza antes de
guardar.

### 5.4 Resolución de settings efectivos

`features/dashboard/services.py` expone:

```python
def effective_settings() -> Settings: ...
```

Lee la fila singleton; si no existe o la DB no está disponible, devuelve
`get_settings()`. Aplica los valores con `Settings.model_copy(update=...)`.
No usa caché persistente: cada ejecución lee la fila, de modo que un cambio se
aplica al siguiente run sin depender del proceso.

`composition.py`, la creación del executor y la API consumen
`effective_settings()`. `config/settings.py` sigue usando `get_settings()` para
la configuración de Django (DB, secretos, estáticos).

La API cambia `max_iterations` a opcional (`None`): si no se envía, el
orquestador usa el valor efectivo; si se envía, el valor de la petición tiene
prioridad y se clampa 1–5. `max_cost_usd` conserva la misma regla.

### 5.5 Consultas y gráficos

`services.py` agrupa:

- `dashboard_summary(days=14)`: salud, contadores, coste/tokens, tendencia y
  distribución.
- `top_slow_runs(limit=5)`: últimas 1000 runs con `baseline_metrics`, ordenadas
  en memoria por tiempo de ejecución.
- `run_metrics(run)`: baseline vs best y reducciones.
- `error_rows()`: runs fallidas e iteraciones con `failure_code`.
- `sql_diff(original, candidate)`: líneas unificadas.

Los gráficos se renderizan como SVG/CSS a partir de listas de puntos; no se
añade Chart.js ni otra librería JS. Las consultas usan `TruncDate`, `Count` y
`Avg`; el detalle usa `prefetch_related("iterations")` para evitar N+1.

### 5.6 Esquema y ERD

Se extiende la introspección del sandbox con:

- `list_tables() -> list[str]`: tablas ordinarias de `public`, sin
  `seed_complete`.
- `foreign_keys` en `TableSchemaInfo`: nombre, columnas locales y tabla/columnas
  referenciadas.
- Detalle de columnas con tipo, nulabilidad y default.

Los campos nuevos son aditivos y con default `[]` para no romper consumidores.
La ERD se genera en Python como texto Mermaid (`erDiagram`) y se renderiza con
`mermaid.min.js` vendorizado. Si el asset no carga, se muestra el texto fuente.

### 5.7 Diff y errores de vista

El diff se calcula en el servidor con `difflib.unified_diff`; nunca se ejecuta
la SQL candidata desde la vista. Si falta un run, se devuelve 404. Si la DB o el
sandbox fallan, la vista muestra un mensaje y el resto del panel sigue
disponible.

## 6. Seguridad

- Todas las vistas usan `@staff_member_required` (o `LoginRequiredMixin`).
- CSRF activo; sesiones de Django; `XFrameOptionsMiddleware`.
- Sin registro, sin recuperación de contraseña y sin API pública nueva.
- La API key se lee solo de `PGOPTIMA_LLM_API_KEY`; no se guarda, no se muestra
  y no se registra.
- `feedback_detail` se muestra crudo solo en local, con aviso explícito.
- Admin de auditorías read-only; `SystemSettings` read-only en Admin.
- Mermaid vendorizado; no se carga ningún script de CDN.
- Se mantiene el bind a `127.0.0.1`; el panel no se anuncia en `0.0.0.0`.
- C1/C2/C3/C8 siguen aceptados solo para local/loopback; el panel no los cierra.

## 7. Pruebas

### Unitarias

- `SystemSettings` singleton, rangos, modelos desconocidos y `save()`.
- `effective_settings()` con fila, sin fila y con DB no disponible.
- Agregados, top lento, diff y generación de Mermaid.
- Serialización de columnas/FK y `list_tables()`.

### Integración

- `GET /dashboard/` anónimo redirige a login; usuario no staff recibe 403;
  staff recibe 200.
- Listado con filtros, paginación y búsqueda.
- Detalle de un run con iteraciones, diff, métricas y ausencia de secretos.
- Errores persistidos.
- Settings válidos se guardan y afectan al siguiente run; inválidos no guardan.
- Esquema real contra `sandbox_db`, incluyendo FK y ERD.
- Admin Unfold: `/admin/` 200, `AuditRun` read-only, `SystemSettings` visible.
- `makemigrations --check` sin cambios pendientes.
- Regresión: suite existente verde.

### Gates

```bash
uv run python manage.py makemigrations --check --dry-run
uv run python -m pytest -q --cov=pg_optima --cov-fail-under=90
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run prek run --all-files
uvx bandit -r src
uv run --with pip-audit pip-audit
```

## 8. Migraciones y entrega

1. Añadir `django-unfold==0.112.0` a `pyproject.toml`, actualizar `uv.lock`,
   reconstruir la imagen y ejecutar `pip-audit`.
2. Añadir apps, middleware, context processors, `UNFOLD`, URLs y login.
3. Crear `features/dashboard` y la migración de `SystemSettings`.
4. Implementar servicios, vistas, templates y estáticos.
5. Registrar modelos en Admin con permisos read-only.
6. Ejecutar migraciones y crear el superusuario.
7. Poblar con `uv run pg-optima eval --dataset evals/dataset/benchmark_queries.json --provider fake`.
8. Verificar el panel con el stack levantado y capturar pantallas para el README.

## 9. Criterios de aceptación

- `/admin/` y `/dashboard/` cargan con el tema Unfold.
- Sin login no se accede a ninguna vista; sin staff no se accede a datos.
- Se pueden filtrar y abrir runs; el detalle muestra diff, métricas, iteraciones
  y errores.
- La vista de errores muestra solo datos persistidos.
- El esquema muestra tablas, columnas, índices, FK y ERD.
- Un cambio válido en Settings se aplica al siguiente run; uno inválido no se
  guarda y muestra el error.
- La API key nunca aparece en HTML, logs ni base de datos.
- La suite completa sigue verde y la cobertura no baja del 90 %.

## 10. Riesgos y decisiones

- **Unfold 0.112.0** exige Django ≥5.2 y Python ≥3.13; el proyecto cumple.
  Se pinnea exacto para evitar cambios visuales y de compatibilidad.
- **Extensión de contratos**: `TableSchemaInfo` gana columnas detalladas y FK.
  Son campos aditivos con default; los consumidores actuales no se rompen.
- **Mermaid vendorizado** añade un asset JS grande; se sirve local y tiene
  fallback de texto. No se usa CDN.
- **Settings en DB**: la fila puede divergir de `.env`; la UI muestra los
  valores efectivos y el fallback. Sin caché para evitar configuraciones
  rancias.
- **Vista local**: el panel no resuelve autenticación de la API ni el
  aislamiento multiusuario; C1/C2/C3/C8 siguen abiertos por diseño.
- **Sin logs**: los errores visibles son los persistidos; para logs hace falta
  otra fase.

## 11. Dependencias

- `django-unfold==0.112.0` (runtime).
- `django.contrib.admin/auth/contenttypes/sessions/messages` (Django).
- `mermaid.min.js` vendorizado en `static/dashboard/vendor/`.
- Sin nuevas dependencias Python para gráficos, diff o HTTP.
