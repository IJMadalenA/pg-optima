SET ROLE sandbox_ddl;
SELECT setseed(0.42);

INSERT INTO customers (email, full_name, country, segment, created_at)
SELECT
    'customer' || i || '@example.com',
    'Customer ' || i,
    (ARRAY['ES', 'US', 'DE', 'FR', 'MX'])[1 + floor(random() * 5)::int],
    (ARRAY['retail', 'smb', 'enterprise'])[1 + floor(random() * 3)::int],
    TIMESTAMPTZ '2023-01-01 00:00:00+00' + (random() * 730) * INTERVAL '1 day'
FROM generate_series(1, 50000) AS s(i);

INSERT INTO products (sku, name, category, price)
SELECT
    'SKU-' || lpad(i::text, 5, '0'),
    'Product ' || i,
    (ARRAY['electronics', 'books', 'home', 'sports', 'beauty'])[1 + floor(random() * 5)::int],
    round((10 + random() * 490)::numeric, 2)
FROM generate_series(1, 5000) AS s(i);

INSERT INTO orders (customer_id, status, total_amount, created_at, paid_at)
SELECT
    1 + floor(random() * 50000)::int,
    status,
    round((5 + random() * 1500)::numeric, 2),
    ts,
    CASE
        WHEN status IN ('paid', 'shipped', 'delivered')
        THEN ts + (random() * 5) * INTERVAL '1 day'
    END
FROM (
    SELECT
        (ARRAY['pending', 'paid', 'shipped', 'delivered', 'cancelled'])[
            1 + floor(random() * 5)::int
        ] AS status,
        TIMESTAMPTZ '2024-01-01 00:00:00+00' + (random() * 730) * INTERVAL '1 day' AS ts
    FROM generate_series(1, 200000)
) AS generated;

INSERT INTO order_items (order_id, product_id, quantity, unit_price)
SELECT
    1 + floor(random() * 200000)::int,
    1 + floor(random() * 5000)::int,
    1 + floor(random() * 3)::int,
    round((10 + random() * 490)::numeric, 2)
FROM generate_series(1, 600000);

INSERT INTO audit_events (entity_type, entity_id, event_type, payload, created_at)
SELECT
    (ARRAY['order', 'customer', 'product'])[1 + floor(random() * 3)::int],
    1 + floor(random() * 200000)::int,
    (ARRAY['created', 'updated', 'cancelled', 'refunded'])[1 + floor(random() * 4)::int],
    jsonb_build_object('source', 'seed', 'seq', i),
    TIMESTAMPTZ '2024-01-01 00:00:00+00' + (random() * 730) * INTERVAL '1 day'
FROM generate_series(1, 300000) AS s(i);

-- Vacuum so cold-start plans see the same all-visible pages as a warm sandbox.
VACUUM (ANALYZE);

GRANT SELECT ON ALL TABLES IN SCHEMA public TO sandbox_ro;

CREATE TABLE seed_complete (
    completed_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO seed_complete DEFAULT VALUES;
REVOKE ALL ON seed_complete FROM PUBLIC, sandbox_ro, sandbox_ddl;

RESET ROLE;
