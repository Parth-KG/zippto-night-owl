-- Q7. Which city has the most negative contribution margin per night order?
-- Same margin as Q6, for night orders since launch, by city. Each city carries the
-- cost of its own night-enabled stores for every night since launch, including
-- nights with no orders. Rank 1 is the answer.
WITH cost AS (
    SELECT * FROM read_json('data/raw/cost_sheet.json')
),
night_orders AS (
    SELECT * FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch AND is_night
),
before_store_cost AS (
    SELECT
        o.city,
        cost.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee
            - r.rider_cost_per_order
            - cost.packaging_cost_per_order AS margin
    FROM night_orders o
    JOIN read_parquet('data/clean/rider_cost_by_hour.parquet') r ON r.hour = o.hour_ist
    CROSS JOIN cost
),
nights AS (
    SELECT night_date
    FROM generate_series(
        TIMESTAMP '2026-09-28',
        (SELECT MAX(order_date_ist) FROM read_parquet('data/clean/orders.parquet') WHERE status = 'DELIVERED'),
        INTERVAL 1 DAY) AS t(night_date)
),
city_store_cost AS (
    SELECT s.city, COUNT(*) * (SELECT night_store_cost_per_store_per_night_inr FROM cost) AS total
    FROM read_parquet('data/clean/stores.parquet') s
    CROSS JOIN nights n
    WHERE s.night_enabled
    GROUP BY s.city
),
by_city AS (
    SELECT
        b.city,
        COUNT(*) AS night_orders,
        (SUM(b.margin) - c.total) / COUNT(*) AS margin_per_night_order
    FROM before_store_cost b
    JOIN city_store_cost c USING (city)
    GROUP BY b.city, c.total
)
SELECT
    RANK() OVER (ORDER BY margin_per_night_order) AS rank,
    city,
    night_orders,
    ROUND(margin_per_night_order, 2) AS margin_per_night_order
FROM by_city
ORDER BY rank;
