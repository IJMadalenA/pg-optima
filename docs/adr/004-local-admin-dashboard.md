# ADR 004: Panel local de administración y dashboard

- **Estado:** Accepted
- **Fecha:** 2026-12-11

## Contexto

`pg-optima` está pensado para un operador único en local. Los resultados de cada
auditoría se persistían en `app_db` (`AuditRun` y `AuditIteration`), pero solo se
consultaban por la API JSON, Swagger, CLI o logs. Faltaba una vista operativa
para responder qué se ejecutó, por qué falló una iteración, cómo está el sandbox
y qué configuración efectiva aplica el motor. La API y el CLI no ofrecen
agregados, diff ni navegación de esquema, y añadir un frontend separado habría
duplicado autenticación y despliegue.

## Decisión

- Django Admin con `django-unfold==0.112.0` en `/admin/`, con los modelos de
  auditoría y `SystemSettings` en solo lectura.
- Dashboard server-rendered en `/dashboard/` que extiende `admin/base_site.html`
  y reutiliza `admin.site.each_context()` para heredar el shell y el tema de
  Unfold.
- `SystemSettings` como fila singleton en `app_db` con los campos no secretos y
  fallback a `.env`; `effective_settings()` se lee en cada run (sin caché), de
  modo que un cambio guardado aplica a la siguiente ejecución.
- La API key sigue fuera de la base de datos y del HTML: solo se lee
  `PGOPTIMA_LLM_API_KEY` y la UI muestra un indicador configurada/no configurada.
- Mermaid v12.4.1 vendorizado en `static/dashboard/vendor/` para el ERD, sin CDN.
- Acceso staff-only con `@staff_member_required`, CSRF y sesiones; el panel se
  sirve en loopback junto al resto del stack.

## Alternativas rechazadas

- **SPA/React:** añade un stack, build y autenticación propios para un panel de
  un solo operador; el Admin ya resuelve login, CSRF y navegación.
- **Solo Django Admin:** los listados del Admin no muestran bien diff, métricas,
  agregados ni ERD, y forzarían formularios duplicados para la configuración.
- **Configuración solo por `.env`:** obliga a reiniciar el proceso y no permite
  ajustar presupuesto o timeouts desde el panel.
- **Mermaid por CDN:** rompe el uso offline/local y añade una dependencia de red
  en una página que debe funcionar sin exposición externa.

## Consecuencias

- La API key nunca se guarda ni se renderiza; el usuario solo ve si está
  configurada.
- La fila de `SystemSettings` puede divergir de `.env`; la UI y los runs usan los
  valores efectivos de la fila, con `.env` como fallback si falta o la DB no está
  disponible.
- No hay caché de settings: guardar aplica los valores al siguiente run, sin
  reiniciar.
- Se incorpora un asset vendorizado de 5.6 MB (`mermaid.min.js`); el texto
  Mermaid queda como fallback si el script no carga.
- El panel es local y no cierra los riesgos C1 (auth/rate limit de la API), C2
  (TLS), C3 (feedback crudo al LLM) ni C8 (hardening de errores): siguen
  aceptados solo para loopback.
- Los errores visibles son los persistidos; no hay visor de logs.

## Referencias

- `docs/superpowers/specs/2026-12-10-admin-dashboard-design.md`
- `docs/superpowers/plans/2026-12-11-admin-dashboard.md`
- `README.md` (sección «Panel local»).
- `docs/adr/003-deterministic-fake-provider-budget.md` (proveedor fake que
  puebla el panel).
