# Zippto Night Owl: are late-night orders making or losing money?

Zippto, a 10-minute grocery app, launched midnight-to-4 AM delivery in 4 cities on 28 Sep 2026 and waived the delivery fee for a random half of users. This repo cleans 16 weeks of order data, measures the unit economics of night orders, reads out the free-delivery experiment, and answers 12 business questions with one DuckDB query each.

**Live dashboard:** https://zippto-night-owl-06.streamlit.app/ (if it has gone to sleep, click "Yes, get this app back up!" and give it a minute)

**Full report:** [report.pdf](report/report.pdf) (or as [Markdown](report/report.md))

**CFO memo:** [one page](report/cfo_memo.md)

**Parts of the report:** [the 12 answers](report/answers.md), [data quality](report/data_quality.md), [unit economics](report/economics.md), [experiment](report/experiment.md)

## How to run

```bash
make setup     # create .venv and install requirements
make data      # download and unzip the dataset into data/raw/
make clean     # clean the data, write data/clean/ and report/data_quality.md
make economics # margin per order, write report/economics.md
make experiment # free delivery vs control, write report/experiment.md
make dashboard-data # write the small aggregated files in app/data/
make answers   # run sql/qNN.sql and write report/answers.md
make memo      # write report/cfo_memo.md from the results
make report    # draw the charts, write report/report.md and print report/report.pdf (needs Google Chrome)
make test      # checks on the data, the answers, the experiment, the dashboard and the report
make dashboard # open the dashboard locally (needs only the committed files)
```

## Definitions

- **Night**: order placed 00:00 to 04:00 IST. Everything else is day.
- **Since launch**: placed on or after 28 Sep 2026, 00:00 IST.
- Answers use cleaned, delivered orders.

## Contribution margin per order

```
net revenue   = 22% x (GMV - discount) + delivery fee
contribution  = net revenue - rider cost (by IST hour) - packaging - night store cost
```

- Rates come from `cost_sheet.json` and `cost_rider_by_hour.csv`.
- Night store cost: every night-enabled store, every night since launch, a fixed cost per store-night, including nights with no orders. Each store-night's cost is shared equally by its night orders; a store-night with no orders is charged to the night orders of its city.
- Refunds are not in the margin formula; `report/economics.md` shows their effect as a sensitivity.

## Experiment: free delivery vs control

- The unit is the assigned customer, including those who never ordered, because customers were randomised.
- Primary metric: night orders per assigned customer since launch. Everything else is secondary.
- 95% intervals come from a bootstrap over customers with a fixed seed; p-values from a z-test on customer-level data.
- Margin is compared before night store cost, because that cost is fixed and shared by both groups.

## Dashboard

`app/streamlit_app.py` shows orders, GMV, AOV, margin per order, repeat rate and on-time %, with filters for city, store, hour band, week and experiment group. Click a city row to see its stores.

- It reads only `app/data/`, written by `src/dashboard_data.py`: totals by date, hour band, store and experiment group. No customer rows or customer ids.
- The files hold sums and counts, never averages, so every filter adds up first and divides once.
- The repeat rate cannot be added up over weeks, hours or stores, so it is counted from the orders for every filter combination.
- With one experiment group selected, margin is shown before night store cost, because that cost is shared by both groups.
- `tests/test_dashboard.py` runs the app, sets the filters and compares what it shows with `report/answers.md`.

## Report and CFO memo

- `src/report.py` joins the report files into one document. It calculates nothing: the text reads every number from the result files. Its last section, `report/m7.md`, is written by hand, and a test checks its numbers against the data.
- `src/memo.py` stops if the data no longer supports the decision, for example if a store in a paused city starts to make money.
- `tests/test_report.py` compares every number in the memo and the report with its source, checks that the free delivery bridge adds up, and fails if a number is typed into the text.

## Layout

```
data/README.md        dataset link and file list (raw data is not committed)
src/fetch_data.py     download and unzip the dataset
src/explore.py        print the schema of every raw file
src/load.py           read the raw files with explicit types
src/clean.py          every cleaning step, logged with row counts
src/economics.py      contribution margin per order and the M2 tables
src/experiment.py     free delivery vs control: balance, effects, novelty, policy view
src/dashboard_data.py totals for the dashboard, written to app/data/
app/streamlit_app.py  the dashboard; app/requirements.txt is what it needs
src/answers.py        runs sql/qNN.sql and writes report/answers.md
src/memo.py           the one-page CFO memo
src/charts.py         the three charts in the report
src/report.py         joins everything into report/report.md and report/report.pdf (style: src/report.css)
sql/                  one DuckDB query per question
report/               the full report, CFO memo, answer table, and the tables and results behind them
tests/                checks on the data, the answers, the experiment, the dashboard and the report
```
