-- Q1. How many delivered orders are there after cleaning (all 16 weeks)?
-- orders.parquet is written by src/clean.py: one row per order, duplicates,
-- test orders and refund rows removed, refunds netted in, timestamps in IST.
SELECT COUNT(*) AS delivered_orders
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED';
