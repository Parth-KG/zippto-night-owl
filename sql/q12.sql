-- Q12. Night orders per assigned user since launch, free delivery vs control, and the % lift.
-- Start from the assignment table and LEFT JOIN the orders, so every assigned user
-- is in the denominator, including users with no orders.
WITH night_counts AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM read_parquet('data/clean/orders.parquet')
    WHERE status = 'DELIVERED' AND since_launch AND is_night
    GROUP BY customer_id
),
per_group AS (
    SELECT
        e.experiment_group,
        COUNT(*) AS assigned_users,
        SUM(COALESCE(n.night_orders, 0)) AS night_orders,
        SUM(COALESCE(n.night_orders, 0)) / COUNT(*) AS per_user
    FROM read_parquet('data/clean/experiment_assignment.parquet') e
    LEFT JOIN night_counts n USING (customer_id)
    GROUP BY e.experiment_group
)
SELECT
    ROUND(f.per_user, 4) AS free_delivery_night_orders_per_user,
    ROUND(c.per_user, 4) AS control_night_orders_per_user,
    ROUND(100.0 * (f.per_user / c.per_user - 1), 2) AS lift_pct
FROM per_group f
JOIN per_group c ON f.experiment_group = 'free_delivery' AND c.experiment_group = 'control';
