# Security Policy

## Supported versions

Security fixes are applied to the current `0.1.x` line and the `main` branch.
Older snapshots and forks are not supported.

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting:

1. Open the repository's **Security** tab.
2. Select **Report a vulnerability**.
3. Include the affected revision, a minimal reproduction, the impact, and any
   preconditions.

Do not open a public issue for an undisclosed vulnerability. If private reporting
is unavailable, contact the maintainer through the GitHub profile before sharing
details publicly.

Reports are reviewed on a best-effort basis. The project does not operate a bug
bounty program.

## Deployment model

`pg-optima` is designed for a single operator on a local machine. The HTTP API is
unauthenticated by design and the Compose ports bind to `127.0.0.1`. It is **not**
a public-facing service.

Do not expose the API, dashboard, PostgreSQL ports, or the Docker socket to an
untrusted network. If the service must run outside loopback, add authentication,
TLS, request rate limiting, sanitized error responses, and a secret manager before
exposing it.

## Security controls

- **SQL gate:** `sqlglot` rejects multiple statements, DML/DDL, `COPY`,
  transaction control, locks, `SELECT INTO`, NUL bytes, and a denylist of
  dangerous functions before any sandbox call.
- **Isolated execution:** queries run against `sandbox_db`, which has no network
  route to `app_db`. `sandbox_ro` is read-only; `sandbox_ddl` can create indexes
  but is not a superuser and cannot read server files.
- **Forced rollback:** every proposed index is created inside a transaction and
  rolled back in `finally`. `COMMIT` and `CONCURRENTLY` are rejected.
- **Exact equivalence:** results are compared in both directions with
  `EXCEPT ALL`; ordered queries use positional verification. A row-count match
  alone is never accepted.
- **Bounded LLM use:** the router, diagnosis, and synthesis calls have strict
  Pydantic contracts, a token/cost budget, a fixed timeout, and one bounded retry.
- **Secret handling:** the LLM API key is read from the environment and is never
  persisted, logged, or rendered. Dashboard settings store non-secret values only.
- **Structured logs:** phase logs contain identifiers, counters, and durations,
  not API keys, DSNs, or full prompts.

## Known limitations

| ID | Limitation | Current stance |
| :--- | :--- | :--- |
| C1 | API has no authentication or rate limiting | Local loopback only |
| C2 | No TLS termination | Local loopback only |
| C3 | Raw `feedback_detail` may be sent to the LLM | Local loopback only |
| C8 | Production error hardening is not implemented | Local loopback only |

Additional limits:

- The SQL gate depends on the sqlglot AST; re-run the fuzz and bypass tests after
  a major sqlglot upgrade.
- `SECURITY DEFINER` functions and third-party PostgreSQL extensions are not
  audited by this project.
- The real OpenAI-compatible provider has not been validated against a live
  account in the test suite; tests use a deterministic fake and an HTTP mock.
- Mutation testing is not part of CI.

## Safe local checklist

- Keep `DEBUG=true` and the development credentials only on a local machine.
- Do not commit `.env`, database volumes, API keys, or session cookies.
- Keep the Compose ports bound to `127.0.0.1`.
- Rebuild the app image after changing `src/` or dependencies:
  `docker compose up -d --build app`.
- Recreate volumes only when you accept losing local data:
  `docker compose down -v`.
- Use sample or synthetic data. Do not point the sandbox at production databases.
