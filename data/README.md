# Data

The raw dataset is not stored in this repo. Fetch it with:

```bash
make data
```

This runs `src/fetch_data.py`, which downloads the zip below and unzips it into `data/raw/`.

- Source: https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip
- Version: v1.1 (9.1 MB zipped, 39 MB unzipped)

| File | Rows (excl. header) | What it holds |
|---|---|---|
| `orders.csv` | 340,249 | one row per order event, including refund rows and planted mess |
| `customers.csv` | 42,000 | customer_id, city, signup_date |
| `experiment_assignment.csv` | 42,000 | customer_id, experiment_group, assigned_at |
| `stores.csv` | 28 | store_id, city, night_enabled |
| `riders.csv` | 240 | rider_id, city |
| `cost_sheet.json` | - | margin on goods, packaging, night store cost |
| `cost_rider_by_hour.csv` | 24 | rider cost per order by IST hour |
| `questions.md` | - | the 12 business questions and definitions |

`make clean` writes the cleaned tables to `data/clean/` (also not committed).
