# Local Admin Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `subagent-driven-development` (recommended) or `executing-plans`. Steps use `- [ ]` checkboxes. Implement task by task with TDD and a commit after each green task.

**Goal:** Añadir un panel local con Django Admin + Unfold y páginas propias para visualizar auditorías, errores, estado, gráficos, esquema y configuración no secreta.

**Architecture:** Django apps `admin/auth/...` con tema Unfold; app `features/dashboard` con `SystemSettings` singleton y vistas server-rendered que extienden `admin/base_site.html`; servicios de consulta/agregación; introspección de esquema extendida; Mermaid vendorizado.

**Tech Stack:** Django 5.2, django-unfold 0.112.0, django-ninja existente, PostgreSQL, pytest-django, ruff, ty, prek, bandit.

**Spec:** `docs/superpowers/specs/2026-12-10-admin-dashboard-design.md`

---

## Task 1: Instalar Unfold y habilitar el shell Django

**Files:**
- Modify: `pyproject.toml` (dependencia `django-unfold==0.112.0`)
- Modify: `uv.lock` (generado)
- Modify: `src/pg_optima/config/settings.py`
- Modify: `src/pg_optima/config/urls.py`
- Create: `src/pg_optima/features/dashboard/__init__.py`
- Create: `src/pg_optima/features/dashboard/apps.py`
- Create: `src/pg_optima/features/dashboard/urls.py`
- Create: `src/pg_optima/features/dashboard/views.py` (placeholder `home` que devuelve 200)
- Create: `src/pg_optima/features/dashboard/templates/dashboard/base.html`
- Test: `tests/integration/test_dashboard_auth.py`

- [ ] **Step 1: Instalar la dependencia**

Run:
```bash
uv add django-unfold==0.112.0
```
Expected: `pyproject.toml` y `uv.lock` actualizados; `uv sync` resuelve sin conflictos.

- [ ] **Step 2: Configurar apps, middleware, templates y Unfold**

En `settings.py`:
```python
INSTALLED_APPS = [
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
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
```
Añadir context processors `request`, `auth`, `messages` a `TEMPLATES`.
Añadir:
```python
LOGIN_URL = "/admin/login/"
LOGIN_REDIRECT_URL = "/dashboard/"
UNFOLD = {
    "SITE_TITLE": "pg-optima",
    "SITE_HEADER": "pg-optima",
    "SITE_URL": "/",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "SIDEBAR": {"navigation": []},
}
```

`urls.py`:
```python
from django.contrib import admin
from django.urls import include, path, re_path
from pg_optima.config.api import api

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", api.urls),
    path("dashboard/", include("pg_optima.features.dashboard.urls")),
]
urlpatterns += [re_path(r"^static/(?P<path>.*)$", serve)]
```
El catch-all de estáticos debe quedar al final.

- [ ] **Step 3: Test RED de login/admin**

`tests/integration/test_dashboard_auth.py`:
```python
import pytest
from django.urls import reverse

@pytest.mark.django_db
def test_admin_login_page_loads(client):
    response = client.get("/admin/login/")
    assert response.status_code == 200
    assert b"pg-optima" in response.content

@pytest.mark.django_db
def test_dashboard_requires_login(client):
    response = client.get("/dashboard/")
    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]
```
Run: `uv run pytest tests/integration/test_dashboard_auth.py -v`
Expected: el segundo test falla si no hay login requerido; el primero falla hasta configurar Unfold.

- [ ] **Step 4: Implementar el placeholder con login**

`views.py`:
```python
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpRequest, HttpResponse

@staff_member_required
def home(request: HttpRequest) -> HttpResponse:
    return HttpResponse("pg-optima dashboard")
```
`urls.py`:
```python
from django.urls import path
from . import views

app_name = "dashboard"
urlpatterns = [path("", views.home, name="home")]
```
`templates/dashboard/base.html`:
```django
{% extends "admin/base_site.html" %}
{% block content %}{% block dashboard_content %}{% endblock %}{% endblock %}
```

- [ ] **Step 5: Migrar y verificar**

Run:
```bash
uv run python manage.py migrate
uv run pytest tests/integration/test_dashboard_auth.py -v
uv run python manage.py check
```
Expected: migraciones de auth/admin aplicadas, 2 tests verdes, check sin errores.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml uv.lock src/pg_optima/config/settings.py src/pg_optima/config/urls.py src/pg_optima/features/dashboard tests/integration/test_dashboard_auth.py
git commit -m "feat: add Unfold admin shell and dashboard app"
```

---

## Task 2: `SystemSettings` y settings efectivos

**Files:**
- Create: `src/pg_optima/features/dashboard/models.py`
- Create: `src/pg_optima/features/dashboard/forms.py`
- Create: `src/pg_optima/features/dashboard/services.py`
- Create: `src/pg_optima/features/dashboard/admin.py`
- Create: `src/pg_optima/features/dashboard/migrations/0001_initial.py`
- Modify: `src/pg_optima/composition.py`
- Modify: `src/pg_optima/config/env.py` (`max_iterations: int = 3`)
- Modify: `.env.example` (`PGOPTIMA_MAX_ITERATIONS=3`)
- Modify: `src/pg_optima/features/audit_sql/service.py`
- Modify: `src/pg_optima/features/audit_sql/schemas.py`
- Modify: `src/pg_optima/features/audit_sql/api.py`
- Test: `tests/unit/test_system_settings.py`
- Test: `tests/integration/test_settings_resolution.py`

- [ ] **Step 1: Tests RED del singleton y validación**

Casos:
- `SystemSettings.load()` devuelve la fila 1 o crea defaults desde `get_settings()`.
- `save()` fuerza `pk=1`; dos saves no crean dos filas.
- `max_iterations=0` o `6` falla `full_clean`.
- `router_model="modelo-inexistente"` falla `full_clean` con mensaje de pricing.
- `effective_settings()` sin fila devuelve `get_settings()`.
- Con fila, devuelve un `Settings` con modelos, presupuesto y timeouts sobrescritos.
- DB no disponible: devuelve `get_settings()` sin lanzar.

- [ ] **Step 2: Modelo**

```python
class SystemSettings(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    router_model = models.CharField(max_length=100)
    diagnosis_model = models.CharField(max_length=100)
    synthesis_model = models.CharField(max_length=100)
    llm_base_url = models.URLField()
    max_iterations = models.PositiveSmallIntegerField(default=3, validators=[MinValueValidator(1), MaxValueValidator(5)])
    max_tokens_per_run = models.PositiveIntegerField(default=16000, validators=[MinValueValidator(1)])
    max_cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=Decimal("0.15"), validators=[MinValueValidator(Decimal("0.000001"))])
    llm_timeout_s = models.FloatField(default=30.0, validators=[MinValueValidator(0.1)])
    run_timeout_s = models.PositiveIntegerField(default=90, validators=[MinValueValidator(1)])
    sandbox_statement_timeout_ms = models.PositiveIntegerField(default=5000, validators=[MinValueValidator(1)])
    sandbox_index_timeout_ms = models.PositiveIntegerField(default=10000, validators=[MinValueValidator(1)])
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def clean(self):
        for field in ("router_model", "diagnosis_model", "synthesis_model"):
            try:
                get_price(getattr(self, field))
            except UnknownModelError as exc:
                raise ValidationError({field: str(exc)}) from None
```
`load()` usa `get_or_create(pk=1, defaults=...)`; los defaults salen de `get_settings()`.

- [ ] **Step 3: Resolver**

En `services.py`:
```python
def effective_settings() -> Settings:
    base = get_settings()
    try:
        row = SystemSettings.objects.filter(pk=1).first()
    except (OperationalError, ProgrammingError):
        return base
    if row is None:
        return base
    return base.model_copy(update={
        "llm_base_url": row.llm_base_url,
        "llm_router_model": row.router_model,
        "llm_diagnosis_model": row.diagnosis_model,
        "llm_synthesis_model": row.synthesis_model,
        "max_iterations": row.max_iterations,
        "max_tokens_per_run": row.max_tokens_per_run,
        "max_cost_usd": row.max_cost_usd,
        "llm_timeout_s": row.llm_timeout_s,
        "run_timeout_s": row.run_timeout_s,
        "sandbox_statement_timeout_ms": row.sandbox_statement_timeout_ms,
        "sandbox_index_timeout_ms": row.sandbox_index_timeout_ms,
    })
```
Usar `effective_settings()` en `composition.orchestrator_scope()` y `executor_scope()`; no en `config/settings.py`.

- [ ] **Step 4: `max_iterations` opcional**

Añadir a `Settings` `max_iterations: int = 3` con validador 1–5 y
`PGOPTIMA_MAX_ITERATIONS=3` a `.env.example`.

`AuditOrchestrator.run(..., max_iterations: int | None = None, ...)`; si es `None`, usar `self._settings.max_iterations`; luego `clamp_max_iterations`.
`AuditRequest.max_iterations: int | None = Field(None, ge=1, le=5)`.
API pasa `payload.max_iterations` (puede ser `None`).
Tests de API existentes se actualizan solo donde asuman 3 explícito.

- [ ] **Step 5: Form y Admin**

`SystemSettingsForm(ModelForm)` con todos los campos; `clean()` llama `full_clean`; `admin.py` registra `SystemSettings` con `has_add_permission=False`, `has_delete_permission=False`, `has_change_permission=False` (solo lectura).

- [ ] **Step 6: Migración y tests**

```bash
uv run python manage.py makemigrations dashboard
uv run pytest tests/unit/test_system_settings.py tests/integration/test_settings_resolution.py -v
uv run python manage.py makemigrations --check --dry-run
```
Expected: migración `0001_initial`, tests verdes, no cambios pendientes.

- [ ] **Step 7: Commit**

```bash
git commit -am "feat: add dashboard system settings"
```

---

## Task 3: Servicios de resumen, errores y diff

**Files:**
- Modify: `src/pg_optima/features/dashboard/services.py`
- Test: `tests/unit/test_dashboard_services.py`

- [ ] **Step 1: Tests RED**

Casos:
- `dashboard_summary()` con 0 runs devuelve ceros y listas vacías.
- Con runs en fechas/estados distintos agrupa por día, cuenta aceptadas/fallidas y suma coste/tokens.
- `top_slow_runs()` ordena por `baseline_metrics["execution_time_ms"]` y respeta `limit`.
- `error_rows()` incluye runs `failed`/`unrecoverable_error` e iteraciones con `failure_code`.
- `sql_diff("SELECT a", "SELECT b")` contiene líneas `-`/`+`; SQL igual devuelve diff vacío.
- `schema_erd`/`mermaid` se prueba en Task 5.

- [ ] **Step 2: Implementar**

Usar `timezone.now()`, `timedelta`, `TruncDate`, `Count`, `Q`, `Sum`.
`dashboard_summary(days=14)` devuelve:
```python
{
  "totals": {"runs": int, "accepted": int, "failed": int, "cost_usd": Decimal, "tokens": int},
  "trend": [{"day": date, "total": int, "accepted": int, "failed": int}],
  "status_counts": {status: count},
  "route_counts": {route: count},
  "recent_runs": list[AuditRun],
}
```
`top_slow_runs(limit=5)` toma `AuditRun.objects.exclude(baseline_metrics=None).order_by("-created_at")[:1000]`, ordena en Python por `execution_time_ms` y recorta.
`error_rows()` devuelve runs e iteraciones en dos listas.

- [ ] **Step 3: Verificar**

```bash
uv run pytest tests/unit/test_dashboard_services.py -v
uv run ruff check src/pg_optima/features/dashboard
```

- [ ] **Step 4: Commit**

```bash
git commit -am "feat: add dashboard query services"
```

---

## Task 4: Vistas, templates y configuración

**Files:**
- Modify: `src/pg_optima/features/dashboard/views.py`
- Modify: `src/pg_optima/features/dashboard/urls.py`
- Modify: `src/pg_optima/features/dashboard/templates/dashboard/base.html`
- Create: `home.html`, `run_list.html`, `run_detail.html`, `error_list.html`, `settings.html`
- Create: `src/pg_optima/features/dashboard/static/dashboard/app.css`
- Test: `tests/integration/test_dashboard_views.py`

- [ ] **Step 1: Tests RED**

- Anónimo redirige; staff 200.
- Home contiene salud, contadores y enlaces.
- Lista filtra por estado/ruta/fecha/búsqueda; página 2 funciona.
- Detalle 200 con diff, métricas, índices e iteraciones; UUID inexistente 404.
- Errores muestra `failure_code` y feedback.
- Settings GET/POST: válido guarda y aparece; inválido no guarda; API key nunca aparece en HTML.
- Todas las páginas extienden el shell Unfold (comprobar `admin/base_site.html` en la cadena de templates o presencia de `id="header"`).

- [ ] **Step 2: Vistas**

Usar `@staff_member_required`; `admin.site.each_context(request)` en el contexto; `Paginator`; `Q` para filtros; `get_object_or_404`; `messages`.
`run_detail` precarga `iterations`; calcula diff y métricas con servicios.
`settings_view` usa `SystemSettingsForm`; en éxito, `messages.success` y redirect a la misma ruta.

- [ ] **Step 3: Templates**

`base.html` extiende `admin/base_site.html`, define `{% block content %}` y una barra de navegación interna. Usar clases de Unfold/Tailwind ya presentes; `app.css` solo para ajustes mínimos (tablas, diff, tarjetas, SVG).
Gráficos: SVG generado en template con `polyline`/`rect` a partir de `trend`; sin JS.
Diff: `<pre>` con clases para líneas `+`/`-`.
Sin `|safe` sobre SQL ni feedback.

- [ ] **Step 4: Verificar**

```bash
uv run pytest tests/integration/test_dashboard_views.py -v
uv run ruff check . && uv run ty check
```

- [ ] **Step 5: Commit**

```bash
git commit -am "feat: add dashboard views and settings UI"
```

---

## Task 5: Esquema, FK y ERD Mermaid

**Files:**
- Modify: `src/pg_optima/core/contracts.py` (`ColumnSchema`, `ForeignKeySchema`, campos aditivos)
- Modify: `src/pg_optima/infra/protocols.py` (`list_tables`)
- Modify: `src/pg_optima/infra/postgres/queries.py`
- Modify: `src/pg_optima/infra/postgres/sandbox.py`
- Modify: `src/pg_optima/features/dashboard/services.py`
- Modify: `src/pg_optima/features/dashboard/views.py`
- Create: `src/pg_optima/features/dashboard/templates/dashboard/schema.html`
- Create: `src/pg_optima/features/dashboard/static/dashboard/vendor/mermaid.min.js` (v12.4.1, MIT)
- Test: `tests/unit/test_schema_contracts.py`
- Test: `tests/integration/test_dashboard_schema.py`

- [ ] **Step 1: Tests RED**

- `TableSchemaInfo` acepta `column_details=[]` y `foreign_keys=[]` por defecto.
- `list_tables()` devuelve solo tablas de `public`, sin `seed_complete`.
- Introspección de `orders` incluye columna con tipo/nulabilidad/default y FK a `customers`.
- `schema_mermaid()` genera `erDiagram` con tablas y relaciones; escapa nombres.
- Vista `/dashboard/schema/` 200, lista tablas, selecciona una y muestra columnas/FK.
- Sandbox caído: vista 200 con mensaje, no 500.

- [ ] **Step 2: Contratos y consultas**

Añadir:
```python
class ColumnSchema(BaseModel):
    name: str
    data_type: str
    nullable: bool
    default: str | None = None

class ForeignKeySchema(BaseModel):
    name: str
    columns: list[str]
    referenced_table: str
    referenced_columns: list[str]
```
`TableSchemaInfo.column_details: list[ColumnSchema] = []`, `foreign_keys: list[ForeignKeySchema] = []`.
Mantener `columns: list[str]` para compatibilidad.
Añadir SQL parametrizado para columnas detalladas y `pg_constraint` (FK) solo de tablas pedidas; `list_tables()` con `pg_class.relkind='r'` y `public`.

- [ ] **Step 3: Servicio y vista**

`schema_mermaid(snapshot)` genera:
```mermaid
erDiagram
  customers {
    int id
    text email
  }
  customers ||--o{ orders : customer_id
```
`schema_view`: `list_tables()`, `introspect_tables([selected])` o todas; manejar errores con `messages.error`.
Cargar Mermaid vendorizado solo en `schema.html`; inicializar con `mermaid.initialize({startOnLoad: true})`; si falla, mostrar `<pre class="mermaid-source">`.

- [ ] **Step 4: Verificar**

```bash
uv run pytest tests/unit/test_schema_contracts.py tests/integration/test_dashboard_schema.py -v
uv run python -m pytest -q
uv run ruff check . && uv run ty check
```

- [ ] **Step 5: Commit**

```bash
git commit -am "feat: add schema browser and Mermaid ERD"
```

---

## Task 6: Admin read-only y navegación Unfold

**Files:**
- Modify: `src/pg_optima/features/dashboard/admin.py`
- Modify: `src/pg_optima/features/audit_sql/admin.py` (crear si no existe)
- Modify: `src/pg_optima/config/settings.py` (`UNFOLD` navigation)
- Test: `tests/integration/test_dashboard_admin.py`

- [ ] **Step 1: Tests RED**

- `/admin/` 200 para staff.
- `AuditRun` y `AuditIteration` no permiten add/change/delete (admin POST/GET).
- `SystemSettings` visible pero read-only.
- Sidebar contiene enlaces a dashboard/runs/errors/schema/settings.

- [ ] **Step 2: Implementar**

`AuditRunAdmin`/`AuditIterationAdmin`: `has_add_permission=False`, `has_change_permission=False`, `has_delete_permission=False`, `list_display`, `search_fields`, `list_filter`.
`SystemSettingsAdmin`: read-only (`has_*` false) o solo `view`; no formulario duplicado.
`UNFOLD["SIDEBAR"]["navigation"]` con items y `permission=lambda request: request.user.is_staff`; usar `reverse_lazy` o URLs nombradas.

- [ ] **Step 3: Verificar**

```bash
uv run pytest tests/integration/test_dashboard_admin.py -v
uv run python manage.py check
```

- [ ] **Step 4: Commit**

```bash
git commit -am "feat: style admin with Unfold and lock audit models"
```

---

## Task 7: Integración final, rebuild y documentación

**Files:**
- Modify: `README.md` (sección Admin, captura/enlace, comandos)
- Create: `docs/adr/004-local-admin-dashboard.md` (decisión Unfold + server-rendered)
- Test: `tests/integration/test_dashboard_e2e.py`

- [ ] **Step 1: Test E2E**

Con stack real:
- `down -v` + `up -d --wait`.
- `migrate` + `createsuperuser` no interactivo o usuario de test.
- `pg-optima eval --provider fake` para poblar.
- `/dashboard/`, `/dashboard/runs/`, detalle, `/dashboard/errors/`, `/dashboard/schema/`, `/dashboard/settings/`, `/admin/` -> 200; sin `sk-`/DSN en HTML.
- Guardar settings y comprobar que el siguiente run usa el valor (por ejemplo `max_iterations=1` en una run con fake).
- `idx_bench_*` = 0.

- [ ] **Step 2: Rebuild**

```bash
docker compose up -d --build app
docker compose exec -T app python manage.py migrate
uv run pg-optima eval --dataset evals/dataset/benchmark_queries.json --provider fake
```

- [ ] **Step 3: Gates completos**

```bash
uv run python -m pytest -q --cov=pg_optima --cov-fail-under=90
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run prek run --all-files
uvx bandit -r src
uv run --with pip-audit pip-audit
uv run python manage.py makemigrations --check --dry-run
```

- [ ] **Step 4: Documentar**

README: cómo crear superusuario, abrir `/dashboard/`, qué muestra cada vista, límites locales y que la API key no se edita. ADR-004: Unfold + dashboard server-rendered + settings DB, alternativas descartadas (SPA, solo Admin, config en .env).

- [ ] **Step 5: Commit**

```bash
git commit -am "docs: document local admin dashboard"
```

---

## Self-review checklist

- [ ] 18 casos de eval siguen pasando y el panel muestra runs reales.
- [ ] `SystemSettings` no guarda secretos; el HTML no contiene `PGOPTIMA_LLM_API_KEY`.
- [ ] `AuditRun`/`AuditIteration` read-only en Admin.
- [ ] `list_tables` excluye `seed_complete` y no accede a `app_db`.
- [ ] Mermaid es local; no hay CDN.
- [ ] API `max_iterations` opcional no rompe consumidores.
- [ ] Migraciones limpias; cold start reproducible.
- [ ] Cobertura ≥90; ruff/ty/prek/bandit/pip-audit limpios.
