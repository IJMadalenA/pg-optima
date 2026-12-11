# django-unfold skill — adaptación a pg-optima

Copia local del skill `ijmadalena/django-unfold-skill` (Apache-2.0, `LICENSE` incluido),
integrada el 2026-12-11 para la etapa de refactor del admin.

## Versiones reales del proyecto

- `django-unfold==0.112.0` (el cuerpo del skill cita 0.90.x).
- Django 5.2, Python 3.13.
- Antes de usar una API nueva, confirma su firma en el paquete instalado o en el
  changelog de Unfold; trata `SKILL.md` como guía, no como contrato de versión.

## Estado actual del admin de pg-optima

- `INSTALLED_APPS` ya coloca `unfold` antes de `django.contrib.admin`.
- `AuditRunAdmin` y `AuditIterationAdmin` heredan de `unfold.admin.ModelAdmin`.
- `SystemSettingsAdmin` todavía hereda de `django.contrib.admin.ModelAdmin`:
  viola la regla 1 del skill y queda sin estilos Unfold.
- `User` y `Group` no están re-registrados con Unfold; verificar su apariencia antes
  de asumir que necesitan el bloque de `references/installation.md`.
- El panel `/dashboard/*` extiende `admin/base_site.html` y usa CSS propio
  (`dashboard/app.css`); funciona, pero duplica patrones que Unfold ya resuelve.
- No están instalados los módulos opcionales `unfold.contrib.*`; no añadirlos sin
  una necesidad concreta.

## Refactor candidato (no ejecutado)

1. Migrar `SystemSettingsAdmin` a `unfold.admin.ModelAdmin`.
2. Re-registrar `User`/`Group` con los formularios de Unfold y el MRO correcto.
3. Usar `@display` para estados/rutas, `list_filter` y `fieldsets`/tabs en los
   admin de auditoría.
4. Evaluar componentes Unfold (cards, charts, datasets) para reemplazar CSS ad-hoc
   del dashboard, sin romper las URLs ni las pruebas actuales.
5. Mantener el panel local, loopback y de un solo operador; no abrir auth nueva.

## Orden de lectura para el refactor

1. `references/installation.md`
2. `references/configuration.md`
3. `references/decorators.md`
4. `references/filters.md`
5. `references/dashboard-components.md`
6. `references/advanced.md`
7. `references/theming.md`

## Seguridad

El admin es local y de un solo operador. Cualquier cambio debe conservar
`is_staff`/`is_superuser`, CSRF, sesiones y el aislamiento de `sandbox_db`.
