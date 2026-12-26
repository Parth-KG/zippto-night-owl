# Zippto Night Owl: are late-night orders making or losing money?

**Parth Krishan Goswami**

Live dashboard: [https://zippto-night-owl-06.streamlit.app/](https://zippto-night-owl-06.streamlit.app/)  
Code and queries: [https://github.com/Parth-KG/zippto-night-owl](https://github.com/Parth-KG/zippto-night-owl)

- [1. Summary](#1-summary)
- [2. The 12 questions (M3)](#2-the-12-questions-m3)
- [3. Data quality (M1)](#3-data-quality-m1)
- [4. Unit economics (M2)](#4-unit-economics-m2)
- [5. Experiment: free delivery vs control (M4)](#5-experiment-free-delivery-vs-control-m4)
- [6. Dashboard (M5)](#6-dashboard-m5)
- [7. CFO memo (M6)](#7-cfo-memo-m6)
- [8. AI judgment (M7)](#8-ai-judgment-m7)

## 1. Summary

**They lose money.** In the 8 weeks since launch a night order lost Rs 21.52 on average, while a day order made Rs 97.17. Over 29,343 night orders that is a loss of Rs 631,513.

- **Why:** the night store cost. A night order makes Rs 48.71 before it, but keeping the stores open costs Rs 70.23 an order.
- **Where:** Gurugram and Hyderabad make 84% of the loss. Their stores get too few night orders to cover a fixed cost of Rs 2,300 a night.
- **Free delivery:** it raised night orders per user by 14.85% (95% CI 10.22% to 19.79%, p < 0.001), but the lift faded from 36.6% in the first week to 0.0% in the last. Giving it to everyone would have made the night result Rs 524,050 worse than charging everyone.
- **Can nights pay?** With everyone paying the fee, Bengaluru and Mumbai together would have made Rs 69,344 (95% CI Rs 23,637 to 114,729). Gurugram and Hyderabad would still have lost Rs 437,373.
- **What this cannot say:** the experiment tested free delivery, not night delivery itself, so it does not settle whether nights build a habit.

**The decision** (section 7): no free night delivery for everyone, pause nights in Gurugram and Hyderabad, and keep Bengaluru and Mumbai open with the fee on.

**The data:** 316,981 delivered orders after cleaning. 3,702 duplicate rows were removed and 102,224 rows were moved from UTC to IST.

**Definitions:** night is an order placed 00:00 to 04:00 IST, and everything else is day. Since launch means on or after 28 Sep 2026, 00:00 IST. All answers use cleaned, delivered orders. Amounts are in rupees.

## 2. The 12 questions (M3)

Answers use cleaned, delivered orders; night is 00:00 to 04:00 IST; since launch is on or after 28 Sep 2026, 00:00 IST.

| Q | Question | Answer |
|---|---|---|
| 1 | How many delivered orders are there after cleaning (all 16 weeks)? | 316,981 |
| 2 | What is the net GMV (GMV minus refunds) by city since launch? Rank the cities. | net gmv: Bengaluru 32,123,771.74; Mumbai 29,164,027.49; Gurugram 17,017,372.66; Hyderabad 16,815,852.52 |
| 3 | What share of orders since launch are night orders (%)? | orders since launch: 173,726; night orders: 29,343; night share pct: 16.89 |
| 4 | What is the average order value (GMV) of night orders and of day orders since launch? | aov: night 475.08; day 575.30 |
| 5 | What is the on-time % (delivered within the promised minutes) for night and for day orders since launch? | on time pct: night 80.31; day 66.58 |
| 6 | What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider cost, packaging and night store cost, including store-nights with no orders)? | contribution margin per order: night -21.52; day 97.17 |
| 7 | Which city has the most negative contribution margin per night order? | margin per night order: Hyderabad -52.14; Gurugram -50.65; Mumbai -9.41; Bengaluru -1.77 |
| 8 | What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more? | night customers: 8,968; repeat customers: 7,687; night repeat rate pct: 85.72 |
| 9 | What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch? | refund rate pct: night 2.72; day 1.81 |
| 10 | How many duplicate order rows did you remove? | 3,702 |
| 11 | How many raw rows have timestamps stamped in UTC? | 102,224 |
| 12 | Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift? | free delivery night orders per user: 0.7467; control night orders per user: 0.6501; lift pct: 14.85 |

### Answers with their queries

#### Q1. How many delivered orders are there after cleaning (all 16 weeks)?

**Answer:** 316,981

Query: `sql/q01.sql`

```sql
-- Q1. How many delivered orders are there after cleaning (all 16 weeks)?
-- orders.parquet is written by src/clean.py: one row per order, duplicates,
-- test orders and refund rows removed, refunds netted in, timestamps in IST.
SELECT COUNT(*) AS delivered_orders
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED';
```

#### Q2. What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.

**Answer:**

| rank | city | net_gmv |
|---|---|---|
| 1 | Bengaluru | 32,123,771.74 |
| 2 | Mumbai | 29,164,027.49 |
| 3 | Gurugram | 17,017,372.66 |
| 4 | Hyderabad | 16,815,852.52 |

Query: `sql/q02.sql`

```sql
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
```

#### Q3. What share of orders since launch are night orders (%)?

**Answer:**

| orders_since_launch | night_orders | night_share_pct |
|---|---|---|
| 173,726 | 29,343 | 16.89 |

Query: `sql/q03.sql`

```sql
-- Q3. Share of orders since launch that are night orders (%).
-- Night = placed 00:00 to 04:00 IST (is_night is hour_ist < 4, set in src/clean.py).
SELECT
    COUNT(*) AS orders_since_launch,
    COUNT(*) FILTER (WHERE is_night) AS night_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*), 2) AS night_share_pct
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch;
```

#### Q4. What is the average order value (GMV) of night orders and of day orders since launch?

**Answer:**

| period | orders | aov |
|---|---|---|
| night | 29,343 | 475.08 |
| day | 144,383 | 575.30 |

Query: `sql/q04.sql`

```sql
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
```

#### Q5. What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?

**Answer:**

| period | orders | on_time_pct |
|---|---|---|
| night | 29,343 | 80.31 |
| day | 144,383 | 66.58 |

Query: `sql/q05.sql`

```sql
-- Q5. On-time % for night and day orders since launch.
-- On time = delivered within the promised minutes, inclusive (delivered <= promised).
-- Promised minutes come from each order: 10 by day, 15 at night.
SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    COUNT(*) AS orders,
    ROUND(100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END), 2) AS on_time_pct
FROM read_parquet('data/clean/orders.parquet')
WHERE status = 'DELIVERED' AND since_launch
GROUP BY is_night
ORDER BY is_night DESC;
```

#### Q6. What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider cost, packaging and night store cost, including store-nights with no orders)?

**Answer:**

| period | orders | contribution_margin_per_order |
|---|---|---|
| night | 29,343 | -21.52 |
| day | 144,383 | 97.17 |

Query: `sql/q06.sql`

```sql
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
```

#### Q7. Which city has the most negative contribution margin per night order?

**Answer:**

| rank | city | night_orders | margin_per_night_order |
|---|---|---|---|
| 1 | Hyderabad | 5,061 | -52.14 |
| 2 | Gurugram | 5,239 | -50.65 |
| 3 | Mumbai | 8,973 | -9.41 |
| 4 | Bengaluru | 10,070 | -1.77 |

Query: `sql/q07.sql`

```sql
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
```

#### Q8. What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?

**Answer:**

| night_customers | repeat_customers | night_repeat_rate_pct |
|---|---|---|
| 8,968 | 7,687 | 85.72 |

Query: `sql/q08.sql`

```sql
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
```

#### Q9. What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?

**Answer:**

| period | refunded_gmv | gmv | refund_rate_pct |
|---|---|---|---|
| night | 378,998.28 | 13,940,154.26 | 2.72 |
| day | 1,503,782.75 | 83,063,651.18 | 1.81 |

Query: `sql/q09.sql`

```sql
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
```

#### Q10. How many duplicate order rows did you remove?

**Answer:** 3,702

Query: `sql/q10.sql`

```sql
-- Q10. How many duplicate order rows did you remove?
-- Read from the cleaning log: exact copies (all raw columns identical) plus
-- near-duplicates (the same order once city spelling and time zone are fixed).
SELECT CAST(SUM(rows_removed) AS BIGINT) AS duplicate_rows_removed
FROM read_csv('report/cleaning_log.csv')
WHERE step_id IN ('exact_duplicates', 'near_duplicates');
```

#### Q11. How many raw rows have timestamps stamped in UTC?

**Answer:** 102,224

Query: `sql/q11.sql`

```sql
-- Q11. How many raw rows have timestamps stamped in UTC?
-- Read from the cleaning log: rows converted from UTC to IST, counted on the
-- raw file before any row was removed. A UTC row ends in 'Z' (legacy_pos).
SELECT rows_affected AS raw_rows_in_utc
FROM read_csv('report/cleaning_log.csv')
WHERE step_id = 'utc_to_ist';
```

#### Q12. Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?

**Answer:**

| free_delivery_night_orders_per_user | control_night_orders_per_user | lift_pct |
|---|---|---|
| 0.7467 | 0.6501 | 14.85 |

Query: `sql/q12.sql`

```sql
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
```

## 3. Data quality (M1)

**Summary:** 340,249 raw rows in `orders.csv` become **316,981 delivered orders**, one row per order, all timestamps in IST, refunds netted into their orders.

### Steps

| # | Step | Rows before | Rows after | Rows removed | Rows affected | Why |
|---|---|---:|---:|---:|---:|---|
| 1 | Load raw orders.csv | 340,249 | 340,249 | 0 | 0 | Every row in the file: orders, refund rows, test orders and duplicates. |
| 2 | Standardise city names | 340,249 | 340,249 | 0 | 102,359 | 13 spellings mapped to 4 cities (trim spaces, lower-case, then map aliases such as Bombay, BLR, Gurgaon, Hyd). No rows removed. |
| 3 | Convert UTC timestamps to IST | 340,249 | 340,249 | 0 | 102,224 | Rows from legacy_pos are stamped in UTC. Add 5 h 30 min so every row is in IST before tagging night (00:00 to 04:00 IST is 18:30 to 22:30 UTC the day before). |
| 4 | Remove exact duplicate rows | 340,249 | 339,116 | 1,133 | 1,133 | All 15 raw columns match an earlier row: the same order written twice. Keep the first copy. |
| 5 | Remove near-duplicate rows | 339,116 | 336,547 | 2,569 | 2,569 | Same order_id and same values once the city is standardised and the time is in IST; only the spelling or the time zone of the copy differed. Keep the first copy. |
| 6 | Remove test orders | 336,547 | 335,647 | 900 | 900 | Rows with is_test = True. They all belong to customer C_TEST_QA (not in customers.csv), have order ids starting with 'T' and GMV of 1.00. |
| 7 | Net refund rows into their orders | 335,647 | 325,642 | 10,005 | 10,005 | A refund is not an order. Each REFUNDED row (id `<order_id>-R`, negative GMV) is moved onto its delivered order as refund_amount, then removed as a row. 66 refunds are full and 9,939 are partial; fully refunded orders stay delivered orders with net GMV 0. |
| 8 | Keep delivered orders only | 325,642 | 316,981 | 8,661 | 8,661 | The questions are on delivered orders. Removed: 8,661 CANCELLED. |

"Rows affected" counts rows changed by a step that removes nothing (city names, time zones) or, for refunds, the orders that received a refund amount.

#### Near-duplicates: what differed between the two copies

- city spelling only: 1,022
- UTC vs IST copy only: 775
- both: 772

### Answers read from this log

- **Q10, duplicate order rows removed: 3,702** (1,133 exact + 2,569 near-duplicates).
- **Q11, raw rows stamped in UTC: 102,224** (every `legacy_pos` row; every `app` row is IST).

### Decisions

- **Duplicates are removed before test orders.** Q10 counts every duplicate row in the raw file, including copies of test orders; the test step then removes each test order once.
- **Near-duplicates are found after fixing city and time zone.** Two rows are the same order only if every value matches once spelling and time zone are standardised, so no real order is merged by mistake.
- **Fully refunded orders stay delivered orders.** They were delivered, then refunded; the refund is netted in, so their net GMV is 0.
- **Refund rows never count as orders.** Their amount is attached to the original order as `refund_amount`.

### Checks on the cleaned orders

Each check counts rows that break a rule; all should be 0.

| Check | Rows found |
|---|---:|
| order_id repeats | 0 |
| order city differs from its store's city | 0 |
| rider works in a different city from the store | 0 |
| GMV of zero or less | 0 |
| discount below 0 or above GMV | 0 |
| delivered order with no delivery time | 0 |
| refund larger than the order's GMV | 0 |
| night order (00:00 to 04:00 IST) before launch | 0 |
| night order from a store that is not night-enabled | 0 |
| delivery fee breaks the rule (day 15, night control 25, night free_delivery 0) | 0 |
| customer missing from customers.csv | 0 |
| customer missing from experiment_assignment.csv | 0 |

The pre-launch night check is the test of the time-zone fix: night delivery did not exist before 28 Sep 2026, so any order between 00:00 and 04:00 IST before then would mean a UTC row was not converted.

### Coverage

- first order (IST): 2026-08-03 06:00:31
- last order (IST): 2026-11-22 23:59:33
- weeks covered: 1 to 16
- delivered orders since launch: 173,726
- night orders since launch: 29,343
- assigned customers with no delivered order: 1,666

## 4. Unit economics (M2)

All figures are for delivered orders since launch (28 Sep 2026, 00:00 IST), in rupees per order unless stated.

### Verdict

**Night orders are margin-negative: -21.52 per order, against 97.17 for a day order.** Before the night store cost a night order makes 48.71; the store cost of 70.23 per order turns it negative. Across 29,343 night orders that is -631,513.43 in total, against 14,030,313.76 from 144,383 day orders.

### Formula

```
net revenue   = 22% x (GMV - discount) + delivery fee
contribution  = net revenue - rider cost (by IST hour) - packaging (7.00) - night store cost
```

- Rider cost per order by the IST hour the order was placed, from `cost_rider_by_hour.csv`.
- The free-delivery group's waived fee is already in the data (fee 0), so it lowers net revenue directly.
- Refunds are not in the formula; the refund sensitivity below shows what they would change.

### Night store cost

- 16 night-enabled stores x 56 nights (28 Sep to 22 Nov) = **896 store-nights**, at 2,300.00 each = **2,060,800.00**.
- Store-nights with zero orders: **0**, costing **0.00**. The store-night list is built from the calendar, not from the orders, so these would still be charged (to the night orders of the same city).
- Night orders per store-night: min 10, median 31, max 66.
- Each store-night's cost is shared equally by its orders: on average 70.23 per night order.
- Night orders from stores that are not night-enabled: **0**.
- Orders placed between 04:00 and 06:00 IST: **0** (stores are closed then).

### Night vs day, per order

| per order, since launch | night | day | night minus day |
|---|---:|---:|---:|
| GMV | 475.08 | 575.30 | -100.22 |
| Discount | 10.84 | 11.73 | -0.89 |
| Goods margin (22% of GMV - discount) | 102.13 | 123.99 | -21.85 |
| Delivery fee | 11.58 | 15.00 | -3.42 |
| Net revenue | 113.71 | 138.99 | -25.28 |
| Rider cost | 58.00 | 34.81 | 23.19 |
| Packaging | 7.00 | 7.00 | 0.00 |
| Night store cost | 70.23 | 0.00 | 70.23 |
| Contribution margin | -21.52 | 97.17 | -118.70 |

#### What drives the gap

A night order earns 118.70 less than a day order. Each line is the night value minus the day value; largest first:

| cause | effect per order |
|---|---:|
| Night store cost per order | -70.23 |
| Rider cost (night hours vs day hours) | -23.19 |
| Basket size (22% of the GMV difference) | -22.05 |
| Delivery fee (night: 25 control, 0 free delivery; day: 15) | -3.42 |
| Promo discount (22% of the discount difference; NIGHT15 at night, SAVE15 by day) | 0.20 |
| Packaging (same for every order) | 0.00 |

### By hour band

![Bar chart of margin per order by hour band](charts/margin_by_hour_band.svg)

*Figure 1. Margin per order by hour band, since launch. Only night orders lose money.*

| hour band | orders | share of orders | AOV (GMV) | net revenue | rider cost | store cost | margin per order |
|---|---:|---:|---:|---:|---:|---:|---:|
| Night 00-04 | 29,343 | 16.89% | 475.08 | 113.71 | 58.00 | 70.23 | -21.52 |
| Morning 06-12 | 30,545 | 17.58% | 573.51 | 138.61 | 34.00 | 0.00 | 97.61 |
| Afternoon 12-17 | 39,435 | 22.70% | 579.37 | 139.88 | 34.00 | 0.00 | 98.88 |
| Evening 17-22 | 59,747 | 34.39% | 573.48 | 138.58 | 34.00 | 0.00 | 97.58 |
| Late evening 22-24 | 14,656 | 8.44% | 575.48 | 139.02 | 42.00 | 0.00 | 90.02 |

No orders fall in 04:00 to 06:00, so that band is not shown.

### By city

![Bar chart of margin per night order by city](charts/night_margin_by_city.svg)

*Figure 2. Margin per night order by city, since launch. The fewer orders a store gets each night, the more it loses on each one.*

| city | night orders | night orders per store-night | night store cost per order | night margin per order | day orders | day margin per order |
|---|---:|---:|---:|---:|---:|---:|
| Hyderabad | 5,061 | 22.59 | 101.80 | -52.14 | 25,581 | 97.14 |
| Gurugram | 5,239 | 23.39 | 98.34 | -50.65 | 25,770 | 97.63 |
| Mumbai | 8,973 | 40.06 | 57.42 | -9.41 | 44,353 | 97.14 |
| Bengaluru | 10,070 | 44.96 | 51.16 | -1.77 | 48,679 | 96.98 |

The store cost is fixed per store-night, so it weighs most where a store gets few night orders. Before store cost a night order makes 48.71, so a store-night needs about **47 orders** to cover its 2,300.00; the average store-night gets 32.7.

Most negative margin per night order: **Hyderabad** (-52.14).

#### Where the night loss comes from

Totals in rupees since launch:

| city | night orders | margin before store cost | night store cost | night result | share of the loss |
|---|---:|---:|---:|---:|---:|
| Hyderabad | 5,061 | 251,303.83 | 515,200.00 | -263,896.17 | 41.79% |
| Gurugram | 5,239 | 249,820.05 | 515,200.00 | -265,379.95 | 42.02% |
| Mumbai | 8,973 | 430,778.42 | 515,200.00 | -84,421.58 | 13.37% |
| Bengaluru | 10,070 | 497,384.28 | 515,200.00 | -17,815.72 | 2.82% |

Every city's night orders make money before the store cost. Closing a store at night saves money only if its store cost stops too.

#### Night margin by store

| store | city | night orders | night orders per store-night | night margin per order | night result |
|---|---|---:|---:|---:|---:|
| SHYD02 | Hyderabad | 1,240 | 22.14 | -54.05 | -67,020.58 |
| SHYD00 | Hyderabad | 1,260 | 22.50 | -53.82 | -67,813.49 |
| SGUR00 | Gurugram | 1,269 | 22.66 | -53.13 | -67,416.63 |
| SHYD01 | Hyderabad | 1,263 | 22.55 | -52.31 | -66,070.15 |
| SGUR01 | Gurugram | 1,340 | 23.93 | -50.33 | -67,436.82 |
| SGUR03 | Gurugram | 1,322 | 23.61 | -50.14 | -66,291.66 |
| SGUR02 | Gurugram | 1,308 | 23.36 | -49.11 | -64,234.84 |
| SHYD03 | Hyderabad | 1,298 | 23.18 | -48.53 | -62,991.95 |
| SMUM03 | Mumbai | 2,245 | 40.09 | -11.61 | -26,060.90 |
| SMUM00 | Mumbai | 2,169 | 38.73 | -10.07 | -21,832.70 |
| SMUM01 | Mumbai | 2,248 | 40.14 | -9.78 | -21,989.74 |
| SMUM02 | Mumbai | 2,311 | 41.27 | -6.29 | -14,538.25 |
| SBEN02 | Bengaluru | 2,494 | 44.54 | -2.75 | -6,855.60 |
| SBEN00 | Bengaluru | 2,517 | 44.95 | -2.36 | -5,952.62 |
| SBEN03 | Bengaluru | 2,471 | 44.12 | -2.28 | -5,644.12 |
| SBEN01 | Bengaluru | 2,588 | 46.21 | 0.25 | 636.62 |

1 of 16 night stores covers its cost: SBEN01.

#### Margin per order by city and hour band

| city | Night 00-04 | Morning 06-12 | Afternoon 12-17 | Evening 17-22 | Late evening 22-24 |
|---|---:|---:|---:|---:|---:|
| Hyderabad | -52.14 | 96.94 | 98.11 | 97.99 | 91.37 |
| Gurugram | -50.65 | 98.12 | 99.33 | 98.04 | 90.26 |
| Mumbai | -9.41 | 97.62 | 98.39 | 97.74 | 90.41 |
| Bengaluru | -1.77 | 97.70 | 99.50 | 96.97 | 88.85 |

### Night orders by experiment group

| experiment group | night orders | delivery fee | net revenue | margin per order |
|---|---:|---:|---:|---:|
| control | 13,589 | 25.00 | 126.99 | -8.31 |
| free_delivery | 15,754 | 0.00 | 102.26 | -32.91 |

Margin per order only; the effect of free delivery on how many night orders people place is in the experiment readout (M4).

### Refund sensitivity

| refund treatment | night | day |
|---|---:|---:|
| A: cost sheet formula (answer) | -21.52 | 97.17 |
| B: refund removes GMV before the 22% | -24.36 | 94.88 |
| C: whole refund lost as cash | -34.44 | 86.76 |

Refunds lower both margins but do not change the sign of either.

## 5. Experiment: free delivery vs control (M4)

Delivered orders only; the unit is the assigned customer, including those who never ordered. Intervals are 95% bootstrap intervals over users (10,000 resamples, seed 42).

### Summary

- **Q12, the primary metric:** 0.7467 night orders per assigned user with free delivery, 0.6501 in control. **Lift 14.85%** (95% CI 10.22% to 19.79%, p < 0.001).
- **The lift fades:** 36.6% in launch week, 0.0% in the last week (95% CI -7.1% to 7.5%).
- **Does it pay?** **No: giving everyone free night delivery would have made the night P&L since launch Rs 524,050 worse** (Rs -892,316 against Rs -368,266 with no free delivery), because the waived Rs 25 fee costs Rs 682,636, while the extra orders bring in only Rs 151,128 and basket and promo differences between the groups add Rs 7,458.

### 5.1 Were the groups alike before the experiment?

Group sizes: 21,098 free delivery, 20,902 control. Sample-ratio-mismatch test against a 50/50 split: p = 0.339, no sign of a broken split.

| before launch (weeks 1 to 8) | free delivery | control | p-value | check |
| --- | ---: | ---: | ---: | ---: |
| Orders per user before launch | 3.408 | 3.414 | 0.826 | ok |
| AOV before launch | 575.71 | 577.87 | 0.138 | ok |
| Users with 1+ order before launch | 86.82% | 85.77% | 0.002 | **flagged** |
| City mix: Bengaluru | 34.39% | 34.06% |  |  |
| City mix: Gurugram | 17.67% | 18.17% |  |  |
| City mix: Hyderabad | 17.67% | 17.85% |  |  |
| City mix: Mumbai | 30.27% | 29.92% |  |  |
| City mix, all cities together |  |  | 0.492 | ok |

With 5 checks, a check is flagged only if its p-value is below 0.01 (0.05 divided by 5). The orders-per-user row is also a dry run of the primary metric on a period with no treatment: it shows a -0.19% difference, as it should.

### 5.2 Effects since launch

| metric | role | free delivery | control | difference (95% CI) | lift | p-value |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Night orders per assigned user | primary | 0.7467 | 0.6501 | 0.0966 (0.0676 to 0.1258) | 14.85% | < 0.001 |
| Share of assigned users with 1+ night order | secondary | 21.53% | 21.18% | 0.35 pts (-0.42 to 1.13) | 1.67% | 0.377 |
| Night AOV (GMV) | secondary | 475.54 | 474.54 | 0.99 (-4.29 to 6.19) | 0.21% | 0.708 |
| Night margin before store cost, per night order | secondary | 37.26 | 61.99 | -24.73 (-25.90 to -23.59) | -39.89% | < 0.001 |
| Night margin before store cost, per assigned user | secondary | 27.82 | 40.30 | -12.48 (-14.12 to -10.79) | -30.96% | < 0.001 |
| Day orders per assigned user | side effect | 3.4539 | 3.4213 | 0.0326 (-0.0264 to 0.0918) | 0.95% | 0.275 |
| Night + day margin before store cost, per assigned user | side effect | 364.37 | 371.84 | -7.47 (-13.78 to -1.19) | -2.01% | 0.020 |

The primary metric is night orders per assigned user, because Q12 asks for it. The other 4 are secondary, so they should clear a stricter bar of p < 0.0125 (0.05 divided by 4).

The extra orders come from people ordering more often, not from more people ordering: conversion moved from 21.18% to 21.53% (p = 0.377, not a reliable difference).

Margin is before night store cost. That cost is fixed and shared by both groups, so it is not split between them.

### 5.3 Does the lift last? (novelty)

![Line chart of the weekly lift in night orders per user with confidence intervals](charts/weekly_lift.svg)

*Figure 3. Lift in night orders per user, free delivery against control, by week. Bars are 95% confidence intervals. The last week's interval includes zero.*

| week | starts | free delivery | control | lift | 95% CI |
| --- | --- | ---: | ---: | ---: | ---: |
| 9 | 28 Sep | 0.1084 | 0.0794 | 36.6% | 27.1% to 46.9% |
| 10 | 05 Oct | 0.1003 | 0.0789 | 27.2% | 18.2% to 37.0% |
| 11 | 12 Oct | 0.0954 | 0.0851 | 12.0% | 4.1% to 20.5% |
| 12 | 19 Oct | 0.0904 | 0.0790 | 14.4% | 6.2% to 23.0% |
| 13 | 26 Oct | 0.0883 | 0.0801 | 10.2% | 2.4% to 18.7% |
| 14 | 02 Nov | 0.0917 | 0.0815 | 12.5% | 4.5% to 21.1% |
| 15 | 09 Nov | 0.0880 | 0.0819 | 7.5% | -0.4% to 16.0% |
| 16 | 16 Nov | 0.0842 | 0.0843 | 0.0% | -7.1% to 7.5% |

**Yes, it fades.** The lift changes by -4.3 points a week (95% CI -5.5 to -3.1). It averages 22.4% over the first 4 weeks (95% CI 16.7% to 28.4%) and 7.5% over the last 4 (95% CI 2.4% to 12.7%). In the last week the interval includes zero, so there is no measurable lift left. The free-delivery group went from 0.1084 to 0.0842 orders per user, while control went from 0.0794 to 0.0843.

### 5.4 Policy view: everyone free, or no one?

**No: giving everyone free night delivery would have made the night P&L since launch Rs 524,050 worse** (Rs -892,316 against Rs -368,266 with no free delivery), because the waived Rs 25 fee costs Rs 682,636, while the extra orders bring in only Rs 151,128 and basket and promo differences between the groups add Rs 7,458.

Each group's average per user is applied to all 42,000 assigned users, over the weeks since launch.

| night P&L since launch, Rs | no one free | everyone free | change |
| --- | ---: | ---: | ---: |
| Night orders | 27,305 | 31,362 | 4,056 |
| Margin before store cost | 1,692,534 | 1,168,484 | -524,050 |
| Night store cost (fixed) | 2,060,800 | 2,060,800 | 0 |
| **Night P&L** | -368,266 | -892,316 | -524,050 |
| Store cost per night order | 75.47 | 65.71 | -9.76 |
| P&L per night order | -13.49 | -28.45 | -14.97 |

Where the change comes from:

| cause | Rs |
| --- | ---: |
| Rs 25 fee given up on orders that would have come anyway | -682,636 |
| Margin on the 4,056 extra orders | 151,128 |
| Basket size (AOV 475.54 against 474.54) | 5,967 |
| Promo discounts (free delivery against control) | 1,491 |
| Rider and packaging cost per order | 0 |
| Saving on store cost | 0 |
| **Total change** | **-524,050** |

The lines are rounded to whole rupees together, so they add up to the total exactly.

The basket and promo lines come from the 27,305 orders that would have come anyway: free-delivery orders had a slightly different basket and discount. Together they are Rs 7,458 (95% CI Rs -24,386 to 38,535), which cannot be told apart from zero. They are listed so the bridge adds up, not as an effect of free delivery.

95% CI for the total change: Rs -592,928 to -453,093.

**Spreading the store cost does not pay for the fee.** More orders lower the store cost per order from Rs 75.47 to Rs 65.71, but the total store bill stays Rs 2,060,800, so no rupee is saved. Only the margin on extra orders can pay for the fee.

**Break-even:** with the same bridge, the extra orders must cover the fee given up less the basket and promo lines: Rs 675,178 at Rs 37.26 an order is 18,122 extra orders, a lift of **66.4%**. The measured lift is 14.85% (4,056 orders), and the top of its interval is 19.79%. If both groups had the same basket and promo use, break-even would be 67.6%, so the answer does not depend on those two lines.

At the last week's order rates the loss is larger: Rs -91,133 a week, against an average of Rs -65,506 a week over the whole period.

With half the users on free delivery, as actually happened, the night P&L was Rs -631,513.

#### If everyone pays the fee, city by city

The same method, one city at a time: the control users' average applied to all assigned users of the city, minus the cost of that city's store-nights.

| city, everyone paying the fee | orders per store-night | margin before store cost, Rs | store cost, Rs | night P&L, Rs | 95% CI | P&L per order |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gurugram | 21.1 | 288,698 | 515,200 | -226,502 | -249,614 to -203,665 | -47.92 |
| Hyderabad | 21.5 | 304,329 | 515,200 | -210,871 | -235,075 to -186,978 | -43.85 |
| Mumbai | 36.7 | 509,114 | 515,200 | -6,086 | -37,374 to 24,862 | -0.74 |
| Bengaluru | 42.6 | 590,630 | 515,200 | 75,430 | 42,833 to 108,568 | 7.90 |

- **Gurugram and Hyderabad lose money even with the fee on:** Rs -437,373 together, and each interval is wholly below zero.
- **Bengaluru and Mumbai together:** Rs 69,344 (95% CI Rs 23,637 to 114,729).
- **Break-even with the fee on:** a night order makes Rs 61.99 before store cost, so a store-night needs about **37 orders**. That is lower than the figure in the unit economics (M2), where about half the night orders paid no fee.
- The cities add up to Rs -368,029, slightly off the Rs -368,266 above, because the groups' city mix is not exactly equal.

### 5.5 Could this result be wrong?

1. **Novelty is the main risk.** The 14.85% is an average over a lift that went from 36.6% to 0.0%. It describes these weeks; it is not a forecast.
2. **One balance check is flagged.** 86.82% of free-delivery users had ordered before launch, against 85.77% in control (p = 0.002). Orders per user and AOV before launch match. Giving both groups the same mix of earlier and new customers moves the lift from 14.85% to 14.84% (95% CI 10.21% to 19.76%), so it does not drive the result.
3. **Contamination: none found in the data.** 0 customers are in both groups, 0 control night orders had free delivery and 0 free-delivery night orders paid a fee. The data cannot show two people sharing one account, or extra orders slowing the riders both groups share.
4. **Users assigned after launch: 0.** 0 signed up after launch; the last sign-up was 03 Aug 2026. So the result is about existing customers, not new ones.
5. **Users with no orders are kept.** 1,666 assigned users never had a delivered order (790 free delivery, 876 control). Dropping them would choose users by what they did after assignment; doing it anyway gives a lift of 14.32%.
6. **Several metrics were tested.** Only the primary one answers Q12. Of the 4 secondary metrics, 2 clear the stricter bar: night margin before store cost, per night order, night margin before store cost, per assigned user.
7. **Night orders could have replaced day orders.** Day orders per user differ by 0.95% (p = 0.275), so there is no sign of that. Counting day orders too, free delivery still changes margin by Rs -7.47 per assigned user (95% CI -13.78 to -1.19).
8. **Refunds are outside the margin formula.** The refund rate on night orders is close in both groups (2.70% free delivery, 2.73% control), so this does not favour either.
9. **8 weeks is short.** The test cannot show whether a longer habit forms, and the policy view assumes everyone would react like the users in the test.

## 6. Dashboard (M5)

**[https://zippto-night-owl-06.streamlit.app/](https://zippto-night-owl-06.streamlit.app/)**

It shows orders, GMV, AOV, margin per order, repeat rate and on-time %, with filters for city, store, hour band, week and experiment group. Click a city to see its stores. With one experiment group picked, margin is shown before the night store cost, because both groups share that cost.

The app sleeps when nobody visits for a while. If it does, click "Yes, get this app back up!" and give it a minute.

## 7. CFO memo (M6)

**From:** Parth Krishan Goswami. **Data:** delivered orders, 28 Sep 2026 to 22 Nov 2026 (8 weeks since launch). **Night:** 00:00 to 04:00 IST.

**The answer:** night delivery loses Rs 21.52 an order, Rs 631,513 in 8 weeks, and free delivery makes that worse, so charge everyone the fee, pause the two weakest cities and give the other two 4 weeks to prove themselves.

### Decision

1. **Do not give everyone free night delivery.** It would have made the night result Rs 524,050 worse than charging everyone.
2. **Pause night delivery in Gurugram and Hyderabad.** All 8 stores there lose about Rs 49 to 54 an order.
3. **Keep Bengaluru and Mumbai open with everyone paying the Rs 25 fee, and review after 4 weeks.** The bar is about 37 orders per store-night, the break-even with the fee on.

### Evidence

**1. Night orders lose money and day orders do not.** Margin per order is Rs -21.52 at night and Rs 97.17 by day. A night order makes Rs 48.71 before the store cost, but keeping a store open costs Rs 2,300 a night, which is Rs 70.23 an order.

**2. Gurugram and Hyderabad make 84% of the loss** (Rs 529,276). Their stores get 22 to 24 orders a night. They would lose money even with everyone paying; the other two together would not.

| city | margin per night order, actual | orders per store-night, actual | orders per store-night, all pay | 8-week result if all pay, Rs (95% CI) |
| --- | ---: | ---: | ---: | ---: |
| Hyderabad | -52.14 | 22.6 | 21.5 | -210,871 (-235,075 to -186,978) |
| Gurugram | -50.65 | 23.4 | 21.1 | -226,502 (-249,614 to -203,665) |
| Mumbai | -9.41 | 40.1 | 36.7 | -6,086 (-37,374 to 24,862) |
| Bengaluru | -1.77 | 45.0 | 42.6 | 75,430 (42,833 to 108,568) |

**3. Free delivery does not pay for itself.** Night orders per user rose 14.85% (95% CI 10.22% to 19.79%); they would have to rise 66.4% to break even. Everyone free, against everyone paying:

| what changes | Rs |
| --- | ---: |
| Rs 25 fee given up on orders that would have come anyway | -682,636 |
| Margin on the 4,056 extra orders | 151,128 |
| Basket size (AOV 475.54 against 474.54) | 5,967 |
| Promo discounts (free delivery against control) | 1,491 |
| Rider and packaging cost per order | 0 |
| Saving on store cost | 0 |
| **Total change** | **-524,050** |

### Risks

- **Growth's claim is only partly answered.** The experiment tested free delivery, not night delivery itself, so it cannot show whether nights build a habit. 85.72% of night customers did order at night again, but free delivery did not reliably bring in more of them (21.53% of users against 21.18%, p = 0.377).
- **The lift fades,** from 36.6% in the first week to 0.0% in the last. The average flatters free delivery.
- **A pause saves money only if the store cost really stops.** That is Rs 1,030,400 over 8 weeks. If it does not, the pause loses the Rs 501,124 those orders made before store cost.
- **Mumbai is a close call.** With everyone paying, its 8-week result is Rs -6,086 and the interval includes zero, so it could land on either side of the bar.
- **Paused customers may order less by day too.** This data cannot show it.

### What would change my mind

- **Gurugram and Hyderabad:** the store cost cannot be stopped, or their stores can reach about 37 orders a night.
- **Bengaluru and Mumbai:** stores below about 37 orders a night at the review. Then pause those too.
- **Free delivery:** a longer test where the lift holds above 66.4%.
- **Habit:** a test that keeps night delivery out of some areas and shows customers order more overall where it runs.

## 8. AI judgment (M7)

I used AI in two separate roles. A coding assistant wrote most of the code and the first drafts of the text, working from my rulings. A second AI chat helped me plan and reviewed each day's summary. I made every decision that changes an answer.

### Where AI helped, and what I decided

| part | what AI did | what I decided |
|---|---|---|
| Cleaning | Counted every odd pattern in the raw file and wrote the 8 steps. | Duplicates come out before test orders, so Q10 is 3,702 and not 3,685. Fully refunded orders stay delivered orders. |
| Margin | Showed me three ways to treat refunds, side by side, and wrote the build. | Use the cost sheet formula, with refunds as a sensitivity. Charge every night-enabled store for every night, from the calendar. |
| Experiment | Wrote the bootstrap and the balance checks. It found one group difference before launch that I had not asked about. | Keep all 42,000 assigned users. Compare the groups before store cost. Name one primary metric in advance. |
| Dashboard and report | Wrote the app, the charts and the PDF build. | What goes on them, and that no customer rows are published. |
| CFO memo | Checked my decision against the data and split the experiment by city. | The decision: no free delivery for everyone, pause two cities, keep two open and review. |

### How I checked it

**By a second method.** All 12 answers come from SQL. Q1, Q10 and Q11 were redone in SQL straight from the raw file, and Q2 to Q9 and Q12 were recomputed in pandas. Both routes gave the same numbers.

**Against a fact the data has to obey.** Night delivery did not exist before launch, so after the UTC to IST fix there must be no orders between 00:00 and 04:00 IST before 28 September. There are none.

**By breaking it on purpose.** I had the checks tested with deliberate mistakes, such as a margin without packaging or a changed number in the memo. The tests failed each time, as they should.

**By rebuilding everything** from the raw files. Every table came out identical.

**By hand:**

- I opened 3 near-duplicate pairs in the raw file and checked that the UTC time plus 5 h 30 min equals the IST time.
- I picked 2 refund rows and found their orders.
- I worked out the margin of night order O0168303 with a calculator (-66.43) and counted the 29 orders that share its store-night.
- I redid the Q12 lift and the 66.4% break-even with a calculator.
- I compared five dashboard numbers on the live link with the answer table.

### Where AI was wrong: a sentence that did not add up

On day 3 the experiment readout had one sentence for the CFO. It said free delivery for everyone would make the night result Rs 524,050 worse, because the fee costs Rs 682,636 and the extra orders bring in only Rs 151,128.

Those two numbers do not give that total. -682,636 + 151,128 is -531,508. Rs 7,458 was missing.

I did not spot it. The second AI chat caught it when it reviewed the day's summary, and I passed it on to be fixed. All 38 tests had passed, because none of them compared the sentence with its own headline.

The missing amount was real but small: free-delivery orders had slightly bigger baskets (Rs 5,967) and slightly smaller promo discounts (Rs 1,491). It was in a table lower down, but not in the sentence. Together those two lines are within chance (95% CI Rs -24,386 to 38,535).

**The fix:** every line is now shown, the lines are rounded together so they add up exactly, and a test reads the printed sentence and does the sum. The headline and the 66.4% break-even did not change.

I then added up the lines myself: -682,636 + 151,128 + 5,967 + 1,491 = -524,050.

**What I took from it:** The sentence looked fine to me because it read smoothly and sounded confident, so I didn't stop to question it, and I accepted it without adding up the numbers myself. That's when I understood that AI can sound right even when it's wrong. Now, before I use a number from AI, I add it up on my own first, and only then do I put it in my work or send it to anyone.

### Smaller mistakes

- **Typed numbers.** I had ruled that every number must come from code. The assistant still typed some by hand on days 2, 3 and 4. On day 5 a new test found more of them left in the older scripts. They were all correct, but they are now computed, and the test fails if one is typed again.
- **Refund link.** Its first check matched refunds to orders on the same id and found 0 matches out of 10,128. The real link is the order id with `-R` added.
- **Layout.** All dashboard tests passed while the live page cut off numbers in narrow windows. It only showed up by looking at the page.
