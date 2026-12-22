-- Q3. Share of orders since launch that are night orders (%).
-- Night = placed 00:00 to 04:00 IST (is_night is hour_ist < 4, set in src/clean.py).
SELECT
    COUNT(*) AS orders_since_launch,
    COUNT(*) FILTER (WHERE is_night) AS night_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*), 2) AS night_share_pct
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch;
