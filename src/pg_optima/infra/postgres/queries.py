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
       a.attnum
FROM pg_attribute AS a
JOIN pg_class AS c ON c.oid = a.attrelid
JOIN pg_namespace AS n ON n.oid = c.relnamespace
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
