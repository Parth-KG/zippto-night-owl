"""Checks on the dashboard. The real app is run, its filters are set, and the numbers
it shows are compared with report/answers.md and the other reports.

Most of these need only the committed files. The ones that recount from the cleaned
orders run after `make clean economics experiment dashboard-data`.
"""

import json
import re
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app" / "streamlit_app.py"
DATA = ROOT / "app" / "data"
CLEAN = ROOT / "data" / "clean"
NIGHT, DAY = "Night 00-04", "Day (all other hours)"
needs_clean = pytest.mark.skipif(not (CLEAN / "order_margin.parquet").exists(), reason="run the pipeline first")


def view(app=APP, **filters):
    """Open the app, set the filters, and return it. Fails if the page shows an error."""
    at = AppTest.from_file(str(app), default_timeout=30).run()
    for key, value in filters.items():
        if key == "weeks":
            at.slider(key="weeks").set_range(*value).run()
        else:
            at.selectbox(key=key).set_value(value).run()
    assert not at.exception
    return at


def shown(at):
    """{label: number} for every tile on the page."""
    return {m.label: m.value for m in at.metric}


def number(text):
    return float(re.search(r"-?[\d,]*\.?\d+", text).group().replace(",", ""))


def table(at, first_column):
    df = next(d.value for d in at.dataframe if first_column in d.value.columns)
    return df.set_index(first_column)


@pytest.fixture(scope="module")
def answers():
    """The answer column of report/answers.md, by question number."""
    summary = (ROOT / "report" / "answers.md").read_text().split("## Queries")[0]
    rows = re.findall(r"^\| (\d+) \| .*? \| ([^|]+) \|$", summary, flags=re.M)
    assert len(rows) == 12
    return {int(q): a.strip() for q, a in rows}


def parts(answer):
    """'aov: night 475.08; day 575.30' -> {'night': 475.08, 'day': 575.3}"""
    return {name.strip(): float(v.replace(",", "")) for name, v in re.findall(r"([\w ]+?):? (-?[\d,]+\.?\d*)(?:;|$)", answer.split(": ", 1)[1])}


@pytest.fixture(scope="module")
def night():
    return view(hours=NIGHT)


@pytest.fixture(scope="module")
def day():
    return view(hours=DAY)


@pytest.fixture(scope="module")
def default():
    return view()


# Every headline number against report/answers.md

def test_q1_orders(answers):
    assert shown(view(weeks=(1, 16)))["Orders"] == answers[1]


def test_q2_net_gmv_by_city(answers, default):
    net = table(default, "City")["Net GMV (Rs)"].round(2).to_dict()
    assert net == parts(answers[2])


def test_q3_night_share(answers, default, night):
    share = 100 * number(shown(night)["Orders"]) / number(shown(default)["Orders"])
    assert f"night_share_pct: {share:.2f}" in answers[3]


@pytest.mark.parametrize("q, tile", [(4, "AOV (Rs)"), (5, "On-time (%)"), (6, "Margin per order (Rs)")])
def test_q4_q5_q6_night_and_day(q, tile, answers, night, day):
    expected = parts(answers[q])
    assert number(shown(night)[tile]) == expected["night"]
    assert number(shown(day)[tile]) == expected["day"]


def test_q7_night_margin_by_city(answers, night):
    assert table(night, "City")["Margin per order (Rs)"].round(2).to_dict() == parts(answers[7])


def test_q8_repeat_rate(answers, night):
    assert f"night_repeat_rate_pct: {shown(night)['Repeat rate (%)']}" in answers[8]


def test_q9_refund_rate(answers, night, day):
    expected = parts(answers[9])
    assert table(night, "Hour band")["Refund rate (%)"].round(2).item() == expected["night"]
    t = table(day, "City")  # rebuild the total from the city rows: refunds / GMV
    refunds = (t["GMV (Rs)"] - t["Net GMV (Rs)"]).sum()
    assert round(100 * refunds / t["GMV (Rs)"].sum(), 2) == expected["day"]


def test_cfo_answer_matches_the_reports(answers, default):
    tiles = shown(default)
    q6 = parts(answers[6])
    assert (number(tiles["Night"]), number(tiles["Day"])) == (q6["night"], q6["day"])
    assert f"lift_pct: {number(tiles['Lift in night orders'])}" in answers[12]
    economics = (ROOT / "report" / "economics.md").read_text()
    assert f"about **{number(tiles['Needed to break even']):.0f} orders**" in economics
    assert f"the average store-night gets {tiles['Actual average']}" in economics
    assert f"**{number(tiles['Change in night profit']):,.0f}**" in (ROOT / "report" / "experiment.md").read_text()


def test_bridge_on_the_page_adds_up(default):
    bridge = next(d.value for d in default.dataframe if "cause" in d.value.columns)["Rs"]
    assert bridge.iloc[:-1].sum() == bridge.iloc[-1] == number(shown(default)["Change in night profit"])


def test_group_margin_matches_experiment_report(night):
    res = json.loads((ROOT / "report" / "experiment_results.json").read_text())["effects"]["margin_per_order"]
    for name, key in (("Free delivery", "free_delivery"), ("Control (pays the fee)", "control")):
        assert np.isclose(table(night, "Experiment group").loc[name, "Margin before store cost (Rs)"], res[key])
        tiles = shown(view(hours=NIGHT, group=name))
        assert "Margin per order (Rs)" not in tiles  # one group: the label must say the store cost is left out
        assert number(tiles["Margin before store cost (Rs)"]) == round(res[key], 2)


# Filters

def test_filter_with_no_orders_explains_itself():
    at = view(hours=NIGHT, weeks=(1, 8))
    assert "No orders match these filters" in at.info[0].value


def test_changing_city_resets_the_store():
    at = view(city="Mumbai")
    at.selectbox(key="store").select_index(1).run()
    at.selectbox(key="city").set_value("Gurugram").run()
    assert not at.exception and at.selectbox(key="store").value == "All stores"


def test_missing_repeat_rate_is_not_a_number(tmp_path):
    """Take one combination out of the lookup: the tile must say so instead of guessing."""
    shutil.copytree(ROOT / "app", tmp_path / "app")
    path = tmp_path / "app" / "data" / "repeat_rate.parquet"
    r = pd.read_parquet(path)
    r[~((r["hours"] == NIGHT) & (r["first_week"] == 9) & (r["last_week"] == 16))].to_parquet(path, index=False)
    st.cache_data.clear()
    try:
        assert shown(view(tmp_path / "app" / "streamlit_app.py", hours=NIGHT))["Repeat rate (%)"] == "not available for this filter"
    finally:
        st.cache_data.clear()


# The data files

def test_no_customer_level_data():
    orders, repeat = (pd.read_parquet(DATA / f) for f in ("orders_by_day.parquet", "repeat_rate.parquet"))
    text = {c for df in (orders, repeat) for c in df.select_dtypes(exclude=["number", "datetime"]).columns}
    assert text == {"hour_band", "city", "store_id", "experiment_group", "hours"}
    for df in (orders, repeat):
        assert not [c for c in df.columns if re.search("customer_id|order_id|rider_id|name|phone", c)]


@needs_clean
def test_sums_match_the_cleaned_orders():
    om, d = pd.read_parquet(CLEAN / "order_margin.parquet"), pd.read_parquet(DATA / "orders_by_day.parquet")
    assert d["orders"].sum() == len(om) and d["on_time_orders"].sum() == om["on_time"].sum()
    for col in ("gmv", "discount", "refund_amount", "goods_margin", "delivery_fee", "rider_cost", "packaging_cost", "store_cost"):
        assert np.isclose(d[col].sum(), om[col].sum()), col


@needs_clean
def test_repeat_rates_recounted_from_orders():
    """40 random filters, each recounted from the orders."""
    om, r = pd.read_parquet(CLEAN / "order_margin.parquet"), pd.read_parquet(DATA / "repeat_rate.parquet")
    keys = ["hours", "first_week", "last_week", "experiment_group", "city", "store_id"]
    assert not r.duplicated(keys).any()
    for row in r.sample(40, random_state=1).itertuples():
        o = om[om["week"].between(row.first_week, row.last_week) & (om["city"] == row.city)
               & (om["experiment_group"] == row.experiment_group)]
        if row.store_id != "All stores":
            o = o[o["store_id"] == row.store_id]
        if row.hours == DAY:
            o = o[~o["is_night"]]
        elif row.hours != "All hours":
            o = o[o["hour_band"] == row.hours]
        n = o.groupby("customer_id").size()
        assert (row.customers, row.repeat_customers) == (len(n), (n >= 2).sum())
