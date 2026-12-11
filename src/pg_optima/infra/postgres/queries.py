TABLES_SQL = """
SELECT c.relname
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relkind IN ('r', 'p')
  AND c.relname <> 'seed_complete'
ORDER BY c.relname
"""

RELATIONS_SQL = """
SELECT c.relname,
       c.reltuples,
       pg_total_relation_size(c.oid) AS total_size_bytes
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relkind IN ('r', 'p')
  AND c.relname = ANY(%s)
ORDER BY c.relname
"""

COLUMNS_SQL = """
SELECT c.relname,
       a.attname,
       format_type(a.atttypid, a.atttypmod) AS format_type,
       a.attnotnull,
       pg_get_expr(d.adbin, d.adrelid) AS default_expr,
       a.attnum
FROM pg_attribute AS a
JOIN pg_class AS c ON c.oid = a.attrelid
JOIN pg_namespace AS n ON n.oid = c.relnamespace
LEFT JOIN pg_attrdef AS d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
WHERE n.nspname = 'public'
  AND c.relname = ANY(%s)
  AND a.attnum > 0
  AND NOT a.attisdropped
ORDER BY c.relname, a.attnum
"""

INDEXES_SQL = """
SELECT tablename AS relname,
       indexname,
       indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename = ANY(%s)
ORDER BY tablename, indexname
"""

STATS_SQL = """
SELECT tablename AS relname,
       attname,
       n_distinct,
       null_frac
FROM pg_stats
WHERE schemaname = 'public'
  AND tablename = ANY(%s)
ORDER BY tablename, attname
"""

FOREIGN_KEYS_SQL = """
SELECT c.relname AS table_name,
       con.conname,
       a.attname AS column_name,
       ref.relname AS referenced_table,
       ref_a.attname AS referenced_column,
       key_ord.ordinality
FROM pg_constraint AS con
JOIN pg_class AS c ON c.oid = con.conrelid
JOIN pg_namespace AS n ON n.oid = c.relnamespace
JOIN pg_class AS ref ON ref.oid = con.confrelid
JOIN LATERAL unnest(con.conkey, con.confkey) WITH ORDINALITY
     AS key_ord(attnum, ref_attnum, ordinality) ON TRUE
JOIN pg_attribute AS a ON a.attrelid = con.conrelid AND a.attnum = key_ord.attnum
JOIN pg_attribute AS ref_a
     ON ref_a.attrelid = con.confrelid AND ref_a.attnum = key_ord.ref_attnum
WHERE con.contype = 'f'
  AND n.nspname = 'public'
  AND c.relname = ANY(%s)
ORDER BY c.relname, con.conname, key_ord.ordinality
"""
