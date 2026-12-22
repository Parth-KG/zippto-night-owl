-- Q6. Contribution margin per order for night and day orders since launch.
--   net revenue  = gross margin on goods x (GMV - discount) + delivery fee   (cost_sheet.json)
--   contribution = net revenue - rider cost (by IST hour) - packaging - night store cost
-- Night store cost = every night-enabled store x every night since launch x the
-- cost per store-night, built from the calendar so nights with no orders still
-- count. It falls on night orders only. Refunds are not in the formula.
WITH cost AS (
    SELECT * FROM read_json('data/raw/cost_sheet.json')
),
orders AS (
    SELECT * FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch
),
before_store_cost AS (
    SELECT
        o.is_night,
        cost.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee
            - r.rider_cost_per_order
            - cost.packaging_cost_per_order AS margin
    FROM orders o
    JOIN read_parquet('data/clean/rider_cost_by_hour.parquet') r ON r.hour = o.hour_ist
    CROSS JOIN cost
),
nights AS (
    SELECT night_date
    FROM generate_series(TIMESTAMP '2026-09-28', (SELECT MAX(order_date_ist) FROM orders), INTERVAL 1 DAY) AS t(night_date)
),
store_nights AS (
    SELECT s.store_id, n.night_date
    FROM read_parquet('data/clean/stores.parquet') s
    CROSS JOIN nights n
    WHERE s.night_enabled
),
night_store_cost AS (
    SELECT COUNT(*) * (SELECT night_store_cost_per_store_per_night_inr FROM cost) AS total
    FROM store_nights
)
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    COUNT(*) AS orders,
    ROUND((SUM(margin) - CASE WHEN is_night THEN (SELECT total FROM night_store_cost) ELSE 0 END) / COUNT(*), 2)
        AS contribution_margin_per_order
FROM before_store_cost
GROUP BY is_night
ORDER BY is_night DESC;
