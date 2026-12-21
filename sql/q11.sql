-- Q11. How many raw rows have timestamps stamped in UTC?
-- Read from the cleaning log: rows converted from UTC to IST, counted on the
-- raw file before any row was removed. A UTC row ends in 'Z' (legacy_pos).
SELECT rows_affected AS raw_rows_in_utc
FROM read_csv('report/cleaning_log.csv')
WHERE step_id = 'utc_to_ist';
