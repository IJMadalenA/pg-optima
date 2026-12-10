# #0001 Pending: harden local stack (loopback ports, non-root app, django-ninja docs, README security)

- 2026-12-10T13:45:16Z `issue`: Pending: harden local stack (loopback ports, non-root app, django-ninja docs, README security) [docker-compose.yml]
- 2026-12-10T14:04:01Z `attempt`: Hardening implemented and committed (0598e53): loopback ports, appuser uid 10001, TEMPLATES+ninja, README. All mandated checks green, mutation 100%. Rejected: docs HTML 200 but /api/v1/ninja/* assets 404 (no staticfiles) -> viewer blank. [src/pg_optima/config/settings.py] (partial)
- 2026-12-10T14:21:56Z `fix`: Committed ddeab76: loopback ports, appuser 10001, django-ninja docs with local static assets (/static/ninja/* 200, CSS content-type), README seguridad. Gate 2: 4 tests, mutation 100%, bandit/pip-audit 0, traversal 400/404, non-DEBUG 404. [src/pg_optima/config/urls.py]
