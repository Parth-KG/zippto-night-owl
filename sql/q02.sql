-- Q2. Net GMV (GMV minus refunds) by city since launch, ranked.
-- Refunds are already netted into their order (refund_amount), so a refund counts
-- at its order's time. Discounts are not subtracted: net GMV = GMV - refunds.
SELECT
    RANK() OVER (ORDER BY SUM(gmv - refund_amount) DESC) AS rank,
    city,
    ROUND(SUM(gmv - refund_amount), 2) AS net_gmv
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch
GROUP BY city
ORDER BY rank;
