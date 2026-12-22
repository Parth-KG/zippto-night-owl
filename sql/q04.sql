-- Q4. Average order value (GMV) of night and of day orders since launch.
-- AOV = average GMV per order, before discounts and refunds.
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch
GROUP BY is_night
ORDER BY is_night DESC;
