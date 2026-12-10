CREATE ROLE sandbox_ro LOGIN PASSWORD 'sandbox_ro'
    NOSUPERUSER NOCREATEDB NOCREATEROLE;

CREATE ROLE sandbox_ddl LOGIN PASSWORD 'sandbox_ddl'
    NOSUPERUSER NOCREATEDB NOCREATEROLE;

GRANT sandbox_ro TO sandbox_ddl;

GRANT CONNECT ON DATABASE sandbox TO sandbox_ro, sandbox_ddl;
GRANT USAGE ON SCHEMA public TO sandbox_ro, sandbox_ddl;
GRANT CREATE ON SCHEMA public TO sandbox_ddl;

REVOKE TEMPORARY ON DATABASE sandbox FROM PUBLIC;

ALTER ROLE sandbox_ro SET default_transaction_read_only = on;
ALTER ROLE sandbox_ro SET statement_timeout = '5000ms';
ALTER ROLE sandbox_ro SET idle_in_transaction_session_timeout = '15000ms';
ALTER ROLE sandbox_ro SET search_path = pg_catalog, public;

ALTER ROLE sandbox_ddl SET statement_timeout = '10000ms';
ALTER ROLE sandbox_ddl SET idle_in_transaction_session_timeout = '15000ms';
ALTER ROLE sandbox_ddl SET search_path = pg_catalog, public;
