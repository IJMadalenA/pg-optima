# django-unfold skill — adaptación a pg-optima

Copia local del skill `ijmadalena/django-unfold-skill`, sincronizada el 2026-12-11
con el commit `e7baf70` (Unfold 0.112.0). Licencia Apache-2.0 en `LICENSE`.

## Versiones reales del proyecto

- `django-unfold==0.112.0`, Django 5.2, Python 3.13.
- El skill actualizado ya documenta 0.112.0; `SKILL.md` y `references/` están
  alineados con la versión instalada.
- Aun así, confirma firmas nuevas en el paquete instalado antes de usarlas.

## Estado actual del admin de pg-optima

- `INSTALLED_APPS` ya coloca `unfold` antes de `django.contrib.admin`.
- `AuditRunAdmin` y `AuditIterationAdmin` heredan de `unfold.admin.ModelAdmin`.
- `SystemSettingsAdmin` hereda de `django.contrib.admin.ModelAdmin`: viola la
  regla 1 y queda sin estilos Unfold.
- `User` y `Group` están registrados con los admin nativos de Django (verificado
  por `admin.site._registry`), no con Unfold.
- El panel `/dashboard/*` extiende `admin/base_site.html` y usa CSS propio
  (`dashboard/app.css`); funciona, pero duplica patrones que Unfold ya resuelve.
- No están instalados los módulos opcionales `unfold.contrib.*`; no añadirlos sin
  una necesidad concreta. `unfold.contrib.filters` no es necesario para
  `list_filter_options`.

## Refactor planificado

Plan detallado: `docs/superpowers/plans/2026-12-11-admin-unfold-refactor.md`.

1. Migrar `SystemSettingsAdmin` a `unfold.admin.ModelAdmin`.
2. Re-registrar `User`/`Group` con formularios Unfold y el MRO correcto.
3. Pulir los admin de auditoría con `@display`, `list_filter_options`,
   `list_select_related` y `compressed_fields`.
4. Migrar cards/tablas del dashboard a componentes Unfold, conservando URLs,
   Chart.js y las pruebas existentes; retirar CSS ad-hoc solo si no cambia el
   comportamiento.
5. Verificar auth staff, CSRF, sesiones, aislamiento de `sandbox_db` y capturas.

## Orden de lectura para el refactor

1. `references/installation.md`
2. `references/configuration.md`
3. `references/decorators.md`
4. `references/filters.md`
5. `references/dashboard-components.md`
6. `references/advanced.md`
7. `references/theming.md`

## Seguridad

El admin es local, loopback y de un solo operador. Cualquier cambio debe conservar
`is_staff`/`is_superuser`, CSRF, sesiones y el aislamiento de `sandbox_db`.
