"""Checks on the experiment readout and Q12. Expected values are recomputed here
from the cleaned orders, not read from src/experiment.py's own columns.

Run `make clean economics experiment` first, then `make test`.
"""

import contextlib
import json
import re
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
CLEAN = ROOT / "data" / "clean"
RESULTS = ROOT / "report" / "experiment_results.json"
sys.path.insert(0, str(ROOT / "src"))

pytestmark = pytest.mark.skipif(not (CLEAN / "experiment_users.parquet").exists(),
                                reason="run `make clean economics experiment` first")


@pytest.fixture(scope="module")
def res():
    return json.loads(RESULTS.read_text())


@pytest.fixture(scope="module")
def assigned():
    return pd.read_parquet(CLEAN / "experiment_assignment.parquet").set_index("customer_id")["experiment_group"]


@pytest.fixture(scope="module")
def night():
    """Delivered night orders since launch, with margin before store cost built from the raw cost files."""
    o = pd.read_parquet(CLEAN / "orders.parquet")
    o = o[o["is_night"] & o["since_launch"]].copy()
    cost = json.loads((ROOT / "data" / "raw" / "cost_sheet.json").read_text())
    rider = pd.read_csv(ROOT / "data" / "raw" / "cost_rider_by_hour.csv").set_index("hour")["rider_cost_per_order"]
    o["margin"] = (cost["gross_margin_on_goods"] * (o["gmv"] - o["discount"]) + o["delivery_fee"]
                   - o["hour_ist"].map(rider) - cost["packaging_cost_per_order"])
    return o


@pytest.fixture(scope="module")
def per_user(assigned, night):
    """Night orders and margin for every assigned user; users with none get 0."""
    g = night.groupby("customer_id")
    u = pd.DataFrame({"group": assigned})
    u["orders"] = g.size().reindex(u.index).fillna(0)
    u["margin"] = g["margin"].sum().reindex(u.index).fillna(0)
    return u


# Q12

def test_q12_sql_matches_pandas_and_report(per_user, res):
    with contextlib.chdir(ROOT):
        sql = duckdb.sql((ROOT / "sql" / "q12.sql").read_text()).df().iloc[0]
    mean = per_user.groupby("group")["orders"].mean()
    lift = 100 * (mean["free_delivery"] / mean["control"] - 1)
    assert sql["free_delivery_night_orders_per_user"] == round(mean["free_delivery"], 4)
    assert sql["control_night_orders_per_user"] == round(mean["control"], 4)
    assert sql["lift_pct"] == round(lift, 2)
    assert np.isclose(res["effects"]["frequency"]["lift_pct"], lift)


def test_every_assigned_user_is_counted_once(assigned):
    users = pd.read_parquet(CLEAN / "experiment_users.parquet")
    assert users["customer_id"].is_unique
    assert set(users["customer_id"]) == set(assigned.index)


def test_no_night_order_is_lost(per_user, night):
    assert per_user["orders"].sum() == len(night)


# Validity of the experiment

def test_sample_ratio_test(assigned, res):
    assert np.isclose(res["randomisation"]["srm_p"], stats.chisquare(assigned.value_counts()).pvalue)


def test_no_contamination(assigned, night):
    group = night["customer_id"].map(assigned)
    assert (night.loc[group == "free_delivery", "delivery_fee"] == 0).all()
    assert (night.loc[group == "control", "delivery_fee"] > 0).all()


# Statistics

def test_p_value_agrees_with_welch_t_test(per_user, res):
    f, c = (per_user.loc[per_user["group"] == g, "orders"] for g in ("free_delivery", "control"))
    welch = stats.ttest_ind(f, c, equal_var=False).pvalue
    assert np.isclose(res["effects"]["frequency"]["p_value"], welch, rtol=0.05)


def test_bootstrap_interval_agrees_with_formula(per_user, res):
    """The bootstrap interval should be close to difference +/- 1.96 standard errors."""
    f, c = (per_user.loc[per_user["group"] == g, "orders"] for g in ("free_delivery", "control"))
    se = np.sqrt(f.var() / len(f) + c.var() / len(c))
    diff = f.mean() - c.mean()
    low, high = res["effects"]["frequency"]["diff_ci"]
    assert abs(low - (diff - 1.96 * se)) < 0.1 * se
    assert abs(high - (diff + 1.96 * se)) < 0.1 * se


def test_bootstrap_is_reproducible():
    from experiment import bootstrap_sums
    users = pd.read_parquet(CLEAN / "experiment_users.parquet")
    a, b = (bootstrap_sums(users, ["night_orders"], n_boot=20) for _ in range(2))
    assert a["control"].equals(b["control"]) and a["free_delivery"].equals(b["free_delivery"])


def test_weekly_rates_add_up_to_q12(res):
    weeks, freq = res["novelty"]["weeks"], res["effects"]["frequency"]
    for g in ("free_delivery", "control"):
        assert np.isclose(sum(w[g] for w in weeks), freq[g])


# Margin and the policy view

def test_margin_before_store_cost(per_user, res):
    g = per_user.groupby("group")
    for name in ("free_delivery", "control"):
        assert np.isclose(res["effects"]["margin_per_user"][name], g["margin"].mean()[name])
        assert np.isclose(res["effects"]["margin_per_order"][name], g["margin"].sum()[name] / g["orders"].sum()[name])


def test_policy_view(per_user, res):
    pol, n = res["policy"], len(per_user)
    mean = per_user.groupby("group")["margin"].mean()
    store_cost = pd.read_parquet(CLEAN / "store_nights.parquet")["store_cost"].sum()
    assert np.isclose(pol["nobody_free"]["night_pnl"], n * mean["control"] - store_cost)
    assert np.isclose(pol["everyone_free"]["night_pnl"], n * mean["free_delivery"] - store_cost)


def test_bridge_components_sum_to_headline(res):
    """In full precision, and in the whole rupees that are printed."""
    pol = res["policy"]
    assert abs(sum(pol["bridge"].values()) - pol["pnl_change"]) < 0.1  # results are stored to 8 digits
    assert sum(pol["bridge_rupees"].values()) == round(pol["pnl_change"])
    for name, value in pol["bridge"].items():
        assert abs(pol["bridge_rupees"][name] - value) < 1


def test_bridge_lines_recomputed_from_orders(assigned, night, res):
    cost = json.loads((ROOT / "data" / "raw" / "cost_sheet.json").read_text())
    group = night["customer_id"].map(assigned)
    f, c = night[group == "free_delivery"], night[group == "control"]
    base = len(assigned) * len(c) / (assigned == "control").sum()
    extra = len(assigned) * len(f) / (assigned == "free_delivery").sum() - base
    rate = cost["gross_margin_on_goods"]
    expected = {"fee_given_up": base * (f["delivery_fee"].mean() - c["delivery_fee"].mean()),
                "extra_orders": extra * f["margin"].mean(),
                "basket": base * rate * (f["gmv"].mean() - c["gmv"].mean()),
                "promo": base * rate * (c["discount"].mean() - f["discount"].mean())}
    for name, value in expected.items():
        assert np.isclose(res["policy"]["bridge"][name], value), name


def test_cfo_sentence_reconciles(res):
    """The rupee amounts in the printed CFO sentence add up to its headline."""
    text = (ROOT / "report" / "experiment.md").read_text()
    sentence = next(line for line in text.splitlines() if line.startswith("- **Does it pay?**"))
    worse, everyone, nobody, _, fee, extra, mix = (int(x.replace(",", "")) for x in re.findall(r"Rs (-?[\d,]*\d)", sentence))
    assert everyone - nobody == -worse
    assert -fee + extra + mix == -worse


def test_break_even_lift(res):
    """At the break-even lift, margin per user is the same with and without the fee."""
    m, lift = res["effects"]["margin_per_order"], res["policy"]["break_even_lift_pct"] / 100
    assert np.isclose((1 + lift) * m["free_delivery"], m["control"])


def test_fee_on_by_city(assigned, night, res):
    """If everyone pays the fee: control orders per control user, times all users, city by city."""
    city = pd.read_parquet(CLEAN / "customers.parquet").set_index("customer_id")["city"].reindex(assigned.index)
    control = night[night["customer_id"].map(assigned) == "control"]
    store_nights = pd.read_parquet(CLEAN / "store_nights.parquet")
    for name, got in res["fee_on_by_city"]["cities"].items():
        here = control[control["city"] == name]
        scale = (city == name).sum() / ((city == name) & (assigned == "control")).sum()
        cost = store_nights[store_nights["city"] == name]["store_cost"]
        assert np.isclose(got["night_pnl"], here["margin"].sum() * scale - cost.sum())
        assert np.isclose(got["orders_per_store_night"], len(here) * scale / len(cost))
        low, high = got["night_pnl_ci"]
        assert low < got["night_pnl"] < high
    fee_on = res["fee_on_by_city"]
    assert np.isclose(fee_on["break_even_orders"], store_nights["store_cost"].mean() / control["margin"].mean())
    assert sorted(fee_on["losing"]["cities"] + fee_on["rest"]["cities"]) == sorted(fee_on["cities"])


def test_actual_night_pnl_matches_m2(per_user, res):
    store_cost = pd.read_parquet(CLEAN / "store_nights.parquet")["store_cost"].sum()
    m2 = pd.read_parquet(CLEAN / "order_margin.parquet").query("is_night and since_launch")["contribution"].sum()
    assert np.isclose(per_user["margin"].sum() - store_cost, m2)
    assert np.isclose(res["actual_night_pnl"], m2)
