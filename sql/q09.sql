-- Q9. Refund rate (refunded GMV as % of GMV) for night and day orders since launch.
-- A refund counts at its order's time (it is netted into the order as refund_amount).
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    ROUND(SUM(refund_amount), 2) AS refunded_gmv,
    ROUND(SUM(gmv), 2) AS gmv,
    ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_pct
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch
GROUP BY is_night
ORDER BY is_night DESC;
