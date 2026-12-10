CREATE ROLE sandbox_ro LOGIN PASSWORD 'sandbox_ro'
    NOSUPERUSER NOCREATEDB NOCREATEROLE;

CREATE ROLE sandbox_ddl LOGIN PASSWORD 'sandbox_ddl'
    NOSUPERUSER NOCREATEDB NOCREATEROLE;

GRANT sandbox_ro TO sandbox_ddl WITH INHERIT FALSE;

DO $$
DECLARE
    function_name text;
    function_oid regprocedure;
BEGIN
    FOR function_name IN
        SELECT unnest(ARRAY[
            'pg_cancel_backend',
            'pg_terminate_backend',
            'pg_read_file',
            'pg_read_binary_file',
            'pg_ls_dir',
            'pg_stat_file',
            'pg_reload_conf',
            'pg_rotate_logfile',
            'pg_sleep',
            'pg_sleep_for',
            'pg_sleep_until',
            'query_to_xml',
            'query_to_xml_and_xmlschema',
            'query_to_xmlschema',
            'table_to_xml',
            'table_to_xml_and_xmlschema',
            'table_to_xmlschema',
            'cursor_to_xml',
            'cursor_to_xmlschema',
            'schema_to_xml',
            'schema_to_xml_and_xmlschema',
            'schema_to_xmlschema',
            'database_to_xml',
            'database_to_xml_and_xmlschema',
            'database_to_xmlschema',
            'ts_stat'
        ]::text[])
    LOOP
        IF NOT EXISTS (
            SELECT 1
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = 'pg_catalog' AND p.proname = function_name
        ) THEN
            RAISE EXCEPTION 'pg_catalog.% does not exist', function_name;
        END IF;

        FOR function_oid IN
            SELECT p.oid::regprocedure
            FROM pg_proc p
            JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = 'pg_catalog' AND p.proname = function_name
        LOOP
            EXECUTE format(
                'REVOKE EXECUTE ON FUNCTION %s FROM PUBLIC, sandbox_ro, sandbox_ddl',
                function_oid
            );
        END LOOP;
    END LOOP;
END
$$;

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
