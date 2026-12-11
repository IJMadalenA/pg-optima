# Admin Unfold Refactor Implementation Plan

> **Status:** Proposed — not started. Requires approval before editing admin code.
> **Skill:** `.opencode/skills/django-unfold/` (synced to Unfold 0.112.0).
> **Goal:** Unificar el admin y el dashboard bajo Unfold, corregir las clases que
> quedaron con el admin nativo y adoptar componentes Unfold sin romper el panel local.

**Architecture:** Django Admin sigue siendo el sistema de autenticación y CRUD;
`/dashboard/*` sigue siendo server-rendered. El refactor es incremental: primero
clases de admin, después presentación de changelists y por último componentes del
dashboard. No se añade SPA, no se añaden módulos `unfold.contrib.*` y no se cambia
el modelo de seguridad local.

**Tech stack:** Django 5.2, django-unfold 0.112.0, Python 3.13, pytest-django.

---

## File map

- Modify: `src/pg_optima/features/dashboard/admin.py` — `SystemSettingsAdmin`, User/Group.
- Modify: `src/pg_optima/features/audit_sql/admin.py` — `@display`, filtros, `select_related`.
- Modify: `src/pg_optima/features/dashboard/templates/dashboard/base.html` — cargar Unfold.
- Modify: `src/pg_optima/features/dashboard/templates/dashboard/home.html` — cards/tabla/chart.
- Modify: `src/pg_optima/features/dashboard/static/dashboard/app.css` — retirar CSS sustituido.
- Test: `tests/integration/test_dashboard_admin.py`, `test_dashboard_e2e.py`, `test_dashboard_views.py`.
- Test: `tests/unit/test_dashboard_services.py` solo si cambia el contexto del dashboard.

## Task 1: Baseline y tests de regresión

**Files:**
- Modify: `tests/integration/test_dashboard_admin.py`
- Read: `tests/integration/test_dashboard_e2e.py`

- [ ] **Step 1: Capturar baseline**

Run:
```bash
uv run pytest tests/integration/test_dashboard_admin.py tests/integration/test_dashboard_e2e.py -q
```

Expected: PASS. Guarda el resultado; el refactor no puede cambiar las URLs ni el
comportamiento de auth.

- [ ] **Step 2: Añadir tests de clases Unfold (RED)**

En `tests/integration/test_dashboard_admin.py`, añade comprobaciones de registro:

```python
from django.contrib import admin
from django.contrib.auth.models import Group, User
from unfold.admin import ModelAdmin as UnfoldModelAdmin

from pg_optima.features.dashboard.admin import SystemSettingsAdmin


def test_system_settings_admin_uses_unfold() -> None:
    assert issubclass(SystemSettingsAdmin, UnfoldModelAdmin)


def test_user_and_group_admin_use_unfold() -> None:
    assert isinstance(admin.site._registry[User], UnfoldModelAdmin)
    assert isinstance(admin.site._registry[Group], UnfoldModelAdmin)
```

- [ ] **Step 3: Ejecutar y confirmar RED**

Run:
```bash
uv run pytest tests/integration/test_dashboard_admin.py -q
```

Expected: FAIL en `SystemSettingsAdmin` y en User/Group.

- [ ] **Step 4: Commit del baseline**

```bash
git add tests/integration/test_dashboard_admin.py
git commit -m "test: assert unfold admin registrations"
```

## Task 2: Migrar SystemSettingsAdmin

**Files:**
- Modify: `src/pg_optima/features/dashboard/admin.py`

- [ ] **Step 1: Cambiar la base**

```python
from unfold.admin import ModelAdmin


@admin.register(SystemSettings)
class SystemSettingsAdmin(ModelAdmin):
    ...
```

Mantén `has_add_permission`, `has_change_permission` y `has_delete_permission`
como están. No cambies el modelo ni la página `/dashboard/settings/`.

- [ ] **Step 2: Verificar el cambio**

Run:
```bash
uv run pytest tests/integration/test_dashboard_admin.py -q
```

Expected: el test de `SystemSettingsAdmin` pasa; User/Group sigue RED.

- [ ] **Step 3: Commit**

```bash
git add src/pg_optima/features/dashboard/admin.py
git commit -m "fix: use unfold admin for system settings"
```

## Task 3: Re-registrar User y Group

**Files:**
- Modify: `src/pg_optima/features/dashboard/admin.py`
- Test: `tests/integration/test_dashboard_admin.py`

- [ ] **Step 1: Implementar el registro Unfold**

```python
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group, User
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm


admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    pass
```

El MRO debe ser `BaseUserAdmin` antes de `ModelAdmin`; no inviertas el orden.

- [ ] **Step 2: Verificar páginas y permisos**

Run:
```bash
uv run pytest tests/integration/test_dashboard_admin.py tests/integration/test_dashboard_auth.py -q
```

Comprueba manualmente con un staff user:
```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/admin/auth/user/
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/admin/auth/group/
```

Expected: tests PASS; ambas páginas 200 para staff y 302 para anónimo.

- [ ] **Step 3: Commit**

```bash
git add src/pg_optima/features/dashboard/admin.py tests/integration/test_dashboard_admin.py
git commit -m "fix: register auth admin with unfold"
```

## Task 4: Pulir AuditRun/AuditIteration

**Files:**
- Modify: `src/pg_optima/features/audit_sql/admin.py`
- Test: `tests/integration/test_dashboard_admin.py`

- [ ] **Step 1: Añadir labels y filtros**

```python
from unfold.decorators import display
from pg_optima.core.contracts import AuditStatus, RouteDecision


class AuditRunAdmin(_ReadOnlyAdmin):
    list_display = ("id", "status_label", "route_label", "created_at", "estimated_cost_usd")
    list_filter = ("status", "route", "created_at")
    list_filter_options = {
        "status": {"label": "Estado", "horizontal": True},
        "route": {"label": "Ruta", "horizontal": True},
    }
    list_select_related = ()

    @display(
        description="Estado",
        label={
            AuditStatus.ACCEPTED.value: "success",
            AuditStatus.PARTIAL_IMPROVEMENT.value: "warning",
            AuditStatus.REJECTED.value: "danger",
            AuditStatus.BUDGET_EXCEEDED.value: "danger",
            AuditStatus.NO_IMPROVEMENT_FOUND.value: "info",
            AuditStatus.TRIVIAL_PASS.value: "info",
            AuditStatus.UNRECOVERABLE_ERROR.value: "danger",
            AuditStatus.FAILED.value: "danger",
        },
    )
    def status_label(self, obj: AuditRun) -> str:
        return obj.status

    @display(description="Ruta")
    def route_label(self, obj: AuditRun) -> str:
        return obj.route or "—"
```

Añade `list_select_related = ("run",)` en `AuditIterationAdmin` y
`compressed_fields = True` en ambos. Mantén el admin read-only.

- [ ] **Step 2: Verificar admin**

Run:
```bash
uv run pytest tests/integration/test_dashboard_admin.py tests/integration/test_dashboard_e2e.py -q
```

Expected: PASS; `/admin/audit_sql/auditruns/` y `/admin/audit_sql/audititerations/`
siguen sin acciones de escritura.

- [ ] **Step 3: Commit**

```bash
git add src/pg_optima/features/audit_sql/admin.py
git commit -m "feat: polish audit admin with unfold displays"
```

## Task 5: Componentes Unfold en el dashboard

**Files:**
- Modify: `src/pg_optima/features/dashboard/templates/dashboard/base.html`
- Modify: `src/pg_optima/features/dashboard/templates/dashboard/home.html`
- Modify: `src/pg_optima/features/dashboard/static/dashboard/app.css`
- Test: `tests/integration/test_dashboard_views.py`, `test_dashboard_e2e.py`

- [ ] **Step 1: Cargar Unfold en el shell**

En `base.html`:
```django
{% load static unfold %}
```

Conserva `{% extends "admin/base_site.html" %}`, `dashboard-nav`, el bloque
`extrastyle` y `app.css` hasta que todos los componentes estén migrados.

- [ ] **Step 2: Migrar KPIs a componentes**

En `home.html`, sustituye las cards HTML actuales por:
```django
{% component "unfold/components/container.html" %}
  <div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
    {% component "unfold/components/card.html" %}
      {% component "unfold/components/text.html" %}Total runs{% endcomponent %}
      {% component "unfold/components/title.html" %}{{ summary.total_runs }}{% endcomponent %}
    {% endcomponent %}
  </div>
{% endcomponent %}
```

Usa nombres de variables reales de `dashboard_summary()`. No cambies los datos
ni las consultas.

- [ ] **Step 3: Migrar tabla y gráfico**

Para la tabla reciente:
```django
{% component "unfold/components/table.html" with table=recent_runs_table %}{% endcomponent %}
```

Para la tendencia, usa `chart/line.html` o `chart/bar.html` con un JSON
`{"labels": [...], "datasets": [...]}` generado en la vista/servicio. No uses un
CDN: el Mermaid vendorizado se queda como está; Chart.js ya es parte de Unfold.

- [ ] **Step 4: Retirar CSS muerto**

Elimina de `app.css` solo las reglas que ya no tengan ningún selector usado.
No borres estilos de `dashboard-nav`, Mermaid ni tablas hasta verificar el HTML
renderizado.

- [ ] **Step 5: Verificar y commit**

```bash
uv run pytest tests/integration/test_dashboard_views.py tests/integration/test_dashboard_e2e.py -q
uv run ruff check .
uv run ty check
git add src/pg_optima/features/dashboard
git commit -m "feat: use unfold components in dashboard"
```

## Task 6: Verificación final

- [ ] **Step 1: Suite completa**

```bash
uv run python -m pytest -q --cov=pg_optima --cov-fail-under=90
uv run ruff format --check .
uv run prek run --all-files
```

- [ ] **Step 2: Manual**

Con el stack levantado y un staff user:
- `/admin/` y `/admin/auth/user/` usan Unfold.
- `/dashboard/`, `/dashboard/runs/`, detalle, errores, esquema y settings: 200.
- Anónimo: 302 a `/admin/login/` en todas.
- Sin fugas de `sk-`, DSN ni credenciales en HTML/logs.
- `idx_bench_*` sigue en 0 tras una evaluación.

- [ ] **Step 3: Capturas**

Actualiza `docs/assets/screenshots/` solo si el cambio visual es intencional;
conserva las capturas anteriores si el layout no cambia.

---

## Acceptance checklist

- [ ] Ningún admin registrado usa `django.contrib.admin.ModelAdmin`.
- [ ] `User`/`Group` usan Unfold y conservan formularios de contraseña.
- [ ] `AuditRun`/`AuditIteration` siguen read-only.
- [ ] Las 6 páginas del dashboard y las páginas admin responden 200 para staff.
- [ ] Anónimo sigue redirigido a login; CSRF y sesiones intactos.
- [ ] Suite completa verde y cobertura ≥90 %.
- [ ] Sin dependencias nuevas ni módulos `unfold.contrib.*` innecesarios.
- [ ] Sin cambios en API, sandbox, presupuesto ni modelos de auditoría.
