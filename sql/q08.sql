-- Q8. Night repeat rate: of customers with at least one night order since launch,
-- what % placed 2 or more night orders since launch?
WITH night_counts AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch AND is_night
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*), 2) AS night_repeat_rate_pct
FROM night_counts;
