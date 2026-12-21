"""Checks on the cleaned data. Run `make clean` first, then `make test`."""

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
ORDERS = ROOT / "data" / "clean" / "orders.parquet"
REFUNDS = ROOT / "data" / "clean" / "refunds.parquet"
LOG = ROOT / "report" / "cleaning_log.csv"
RAW_ORDERS = ROOT / "data" / "raw" / "orders.csv"

pytestmark = pytest.mark.skipif(not ORDERS.exists(), reason="run `make clean` first")

# The same cleaning written again in SQL, straight from the raw file, so the
# pandas pipeline is checked by an independent method.
NORMALISED_RAW_SQL = f"""
WITH raw AS (SELECT * FROM read_csv('{RAW_ORDERS}', all_varchar = true)),
norm AS (
    SELECT order_id, customer_id, store_id, rider_id,
        CASE lower(trim(city))
            WHEN 'bangalore' THEN 'bengaluru' WHEN 'blr' THEN 'bengaluru'
            WHEN 'bombay' THEN 'mumbai' WHEN 'gurgaon' THEN 'gurugram'
            WHEN 'hyd' THEN 'hyderabad' ELSE lower(trim(city)) END AS city,
        CASE WHEN created_at LIKE '%Z'
            THEN strptime(created_at, '%Y-%m-%dT%H:%M:%SZ') + INTERVAL 330 MINUTE
            ELSE strptime(created_at, '%Y-%m-%d %H:%M:%S') END AS created_at_ist,
        status, gmv, discount, delivery_fee, promo_code,
        promised_minutes, delivered_minutes, is_test
    FROM raw
)
"""


def scalar(sql):
    """Run a query that returns one value and return that value."""
    return duckdb.sql(sql).fetchall()[0][0]


@pytest.fixture(scope="module")
def orders():
    return pd.read_parquet(ORDERS)


@pytest.fixture(scope="module")
def log():
    return pd.read_csv(LOG).set_index("step_id")


def test_one_row_per_order(orders):
    assert orders["order_id"].is_unique


def test_only_delivered_orders(orders):
    assert (orders["status"] == "DELIVERED").all()


def test_no_test_orders(orders):
    assert not (orders["customer_id"] == "C_TEST_QA").any()
    assert not orders["order_id"].str.startswith("T").any()


def test_four_clean_city_names(orders):
    assert set(orders["city"]) == {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}


def test_utc_rows_shifted_by_5h30(orders):
    utc = orders[orders["was_utc"]]
    original = pd.to_datetime(utc["created_at_raw"], utc=True).dt.tz_localize(None)
    assert ((utc["created_at_ist"] - original) == pd.Timedelta(hours=5, minutes=30)).all()


def test_night_window(orders):
    assert (orders["is_night"] == (orders["created_at_ist"].dt.hour < 4)).all()
    assert not (orders["is_night"] & ~orders["since_launch"]).any(), "night order before launch"


def test_refunds_netted_not_counted(orders):
    refunds = pd.read_parquet(REFUNDS)
    assert not orders["order_id"].str.endswith("-R").any()
    assert (orders["refund_amount"] > 0).sum() == len(refunds)
    assert np.isclose(orders["refund_amount"].sum(), refunds["refund_amount"].sum())
    assert (orders["net_gmv"] >= -1e-9).all()


def test_log_rows_add_up(log, orders):
    steps = log.sort_values("step_no")
    assert (steps["rows_after"].iloc[:-1].values == steps["rows_before"].iloc[1:].values).all()
    assert steps["rows_after"].iloc[-1] == len(orders)


def test_q1_matches_sql_on_raw(orders):
    sql = NORMALISED_RAW_SQL + """
        SELECT COUNT(*) FROM (SELECT DISTINCT * FROM norm)
        WHERE status = 'DELIVERED' AND is_test = 'False'
    """
    assert scalar(sql) == len(orders)


def test_q10_matches_sql_on_raw(log):
    sql = NORMALISED_RAW_SQL + """
        SELECT (SELECT COUNT(*) FROM raw) - (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM norm))
    """
    from_log = log.loc["exact_duplicates", "rows_removed"] + log.loc["near_duplicates", "rows_removed"]
    assert scalar(sql) == from_log


def test_q11_matches_sql_on_raw(log):
    sql = f"SELECT COUNT(*) FROM read_csv('{RAW_ORDERS}', all_varchar = true) WHERE created_at LIKE '%Z'"
    assert scalar(sql) == log.loc["utc_to_ist", "rows_affected"]
