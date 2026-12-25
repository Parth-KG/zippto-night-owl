"""Checks on the margin build and on Q2 to Q9: each SQL answer is recomputed in pandas.

Run `make clean economics` first, then `make test`.
"""

import contextlib
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
CLEAN = ROOT / "data" / "clean"
LAUNCH = pd.Timestamp("2026-09-28")

pytestmark = pytest.mark.skipif(not (CLEAN / "order_margin.parquet").exists(),
                                reason="run `make clean economics` first")


def run_sql(name):
    with contextlib.chdir(ROOT):  # queries use paths relative to the repo root
        return duckdb.sql((ROOT / "sql" / name).read_text()).df()


@pytest.fixture(scope="module")
def cost():
    return json.loads((ROOT / "data" / "raw" / "cost_sheet.json").read_text())


@pytest.fixture(scope="module")
def om():
    return pd.read_parquet(CLEAN / "order_margin.parquet")


@pytest.fixture(scope="module")
def sl(om):
    """Delivered orders since launch."""
    return om[om["since_launch"]]


@pytest.fixture(scope="module")
def sn():
    return pd.read_parquet(CLEAN / "store_nights.parquet")


@pytest.fixture(scope="module")
def stores():
    return pd.read_parquet(CLEAN / "stores.parquet")


# Store-night cost

def test_store_nights_cover_every_enabled_store_every_night(sn, stores, om):
    nights = pd.date_range(LAUNCH, om["order_date_ist"].max(), freq="D")
    enabled = stores.loc[stores["night_enabled"], "store_id"]
    assert len(sn) == len(enabled) * len(nights)
    assert set(sn["store_id"]) == set(enabled)
    assert not sn.duplicated(["store_id", "night_date"]).any()


def test_store_cost_adds_up_to_every_store_night(sn, om, cost):
    total = len(sn) * cost["night_store_cost_per_store_per_night_inr"]
    assert np.isclose(om["store_cost"].sum(), total)


def test_store_cost_only_on_night_orders(om):
    assert (om.loc[~om["is_night"], "store_cost"] == 0).all()
    assert (om.loc[om["is_night"], "store_cost"] > 0).all()


def test_no_night_orders_from_stores_without_night_service(om, stores):
    enabled = set(stores.loc[stores["night_enabled"], "store_id"])
    assert om.loc[om["is_night"], "store_id"].isin(enabled).all()


# Margin per order

def test_contribution_formula(om, cost):
    rider = pd.read_parquet(CLEAN / "rider_cost_by_hour.parquet").set_index("hour")["rider_cost_per_order"]
    net_revenue = cost["gross_margin_on_goods"] * (om["gmv"] - om["discount"]) + om["delivery_fee"]
    expected = net_revenue - om["hour_ist"].map(rider) - cost["packaging_cost_per_order"] - om["store_cost"]
    assert np.allclose(om["contribution"], expected)


def test_hour_bands(om):
    assert om["hour_band"].notna().all()
    assert not om["hour_ist"].between(4, 5).any(), "orders between 04:00 and 06:00"
    assert ((om["hour_band"] == "Night 00-04") == om["is_night"]).all()


def test_q06_sql_matches_pandas(sl):
    sql = run_sql("q06.sql").set_index("period")["contribution_margin_per_order"]
    pandas = sl.groupby("period")["contribution"].mean().round(2)
    assert sql.loc["night"] == pandas.loc["night"]
    assert sql.loc["day"] == pandas.loc["day"]


def test_q07_sql_matches_pandas(sl):
    sql = run_sql("q07.sql")
    pandas = sl[sl["is_night"]].groupby("city")["contribution"].mean().round(2).sort_values()
    assert list(sql["city"]) == list(pandas.index)
    assert np.allclose(sql["margin_per_night_order"], pandas.values)


# Q2 to Q5, Q8, Q9

def test_q02_net_gmv(sl):
    sql = run_sql("q02.sql").set_index("city")["net_gmv"]
    pandas = (sl["gmv"] - sl["refund_amount"]).groupby(sl["city"]).sum().round(2)
    assert np.allclose(sql.sort_index(), pandas.sort_index())
    assert list(sql.index) == list(pandas.sort_values(ascending=False).index)


def test_q03_night_share(sl):
    assert run_sql("q03.sql")["night_share_pct"].iat[0] == round(100 * sl["is_night"].mean(), 2)


def test_q04_aov(sl):
    sql = run_sql("q04.sql").set_index("period")["aov"]
    pandas = sl.groupby("period")["gmv"].mean().round(2)
    assert np.allclose(sql.sort_index(), pandas.sort_index())


def test_q05_on_time_inclusive(sl):
    sql = run_sql("q05.sql").set_index("period")["on_time_pct"]
    on_time = sl["delivered_minutes"] <= sl["promised_minutes"]
    pandas = (100 * on_time.groupby(sl["period"]).mean()).round(2)
    assert np.allclose(sql.sort_index(), pandas.sort_index())


def test_q08_night_repeat_rate(sl):
    counts = sl[sl["is_night"]].groupby("customer_id").size()
    assert run_sql("q08.sql")["night_repeat_rate_pct"].iat[0] == round(100 * (counts >= 2).mean(), 2)


def test_q09_refund_rate(sl):
    sql = run_sql("q09.sql").set_index("period")["refund_rate_pct"]
    g = sl.groupby("period")
    pandas = (100 * g["refund_amount"].sum() / g["gmv"].sum()).round(2)
    assert np.allclose(sql.sort_index(), pandas.sort_index())


def test_night_totals_by_city_and_store():
    """The city and store tables in the report, recounted from the orders."""
    res = json.loads((ROOT / "report" / "economics_results.json").read_text())
    night = pd.read_parquet(CLEAN / "order_margin.parquet").query("is_night and since_launch")
    for rows, key in ((res["cities"], "city"), (res["stores"], "store_id")):
        assert np.isclose(sum(r["contribution"] for r in rows), night["contribution"].sum())
        for r in rows:
            here = night[night[key] == r[key]]
            assert r["orders"] == len(here)
            assert np.isclose(r["margin_per_order"], here["contribution"].mean())
            assert np.isclose(r["before"] - r["store_cost"], r["contribution"])
