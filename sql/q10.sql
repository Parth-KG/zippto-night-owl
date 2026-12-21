-- Q10. How many duplicate order rows did you remove?
-- Read from the cleaning log: exact copies (all raw columns identical) plus
-- near-duplicates (the same order once city spelling and time zone are fixed).
SELECT CAST(SUM(rows_removed) AS BIGINT) AS duplicate_rows_removed
FROM read_csv('report/cleaning_log.csv')
WHERE step_id IN ('exact_duplicates', 'near_duplicates');
