"""Build the small files the dashboard reads (M5).

The dashboard is deployed from this repo, and data/clean/ is not committed, so it
needs its own data. These files hold totals only: no customer rows and no customer,
order or rider ids.

Outputs, all in app/data/
- orders_by_day.parquet   sums and counts per date, hour band, store and experiment group
- repeat_rate.parquet     customers with 1+ and 2+ orders, for every filter the dashboard offers
- headline.json           the numbers in the CFO answer at the top of the page

Why sums and not averages: the average of two averages is wrong when the groups differ
in size. With sums, any filter can add up the rows first and divide once at the end.
"""

import json

import pandas as pd

from clean import CLEAN, REPORT, ROOT
from load import load_cost_sheet

OUT = ROOT / "app" / "data"
NIGHT = "Night 00-04"
ALL_HOURS, DAY, ALL_STORES = "All hours", "Day (all other hours)", "All stores"

KEYS = ["order_date_ist", "week", "hour_band", "city", "store_id", "experiment_group"]
SUMS = ["gmv", "discount", "refund_amount", "goods_margin", "delivery_fee",
        "rider_cost", "packaging_cost", "store_cost"]


def orders_by_day(om):
    """One row per date, hour band, store and experiment group, with sums and counts only."""
    g = om.groupby(KEYS, observed=True)
    out = g[SUMS].sum()
    out.insert(0, "orders", g.size())
    out.insert(1, "on_time_orders", g["on_time"].sum())
    return out.reset_index().rename(columns={"order_date_ist": "date"})


def repeat_counts(om):
    """Customers with 1+ order and with 2+ orders, for every hour filter, week range and store.

    A repeat rate cannot be added up over weeks, hours or stores: a customer with one
    order in each of two weeks repeats over both weeks, but in neither week alone. So
    each combination is counted from the orders. Cities and experiment groups can be
    added, because every customer belongs to exactly one city and one group.
    """
    per_customer = om.groupby("customer_id")[["city", "experiment_group"]].nunique()
    assert (per_customer == 1).all().all(), "a customer is in two cities or two groups"

    hour_filters = {ALL_HOURS: om, DAY: om[~om["is_night"]]}
    hour_filters |= {band: rows for band, rows in om.groupby("hour_band", observed=True)}
    weeks = range(om["week"].min(), om["week"].max() + 1)
    whole_city = om.assign(store_id=ALL_STORES)["store_id"]

    parts = []
    for hours, rows in hour_filters.items():
        for store in (whole_city.loc[rows.index], rows["store_id"]):
            place = ["experiment_group", "city", "store_id"]
            # One row per customer and store; column w holds their orders up to the end of week w.
            weekly = rows.assign(store_id=store).groupby([*place, "customer_id", "week"]).size().unstack(fill_value=0)
            total = weekly.reindex(columns=weeks, fill_value=0).cumsum(axis=1)
            total[weeks[0] - 1] = 0
            for first in weeks:
                for last in range(first, weeks[-1] + 1):
                    n = total[last] - total[first - 1]
                    counts = pd.DataFrame({"customers": n >= 1, "repeat_customers": n >= 2}).groupby(level=place).sum()
                    counts = counts[counts["customers"] > 0].reset_index()
                    parts.append(counts.assign(hours=hours, first_week=first, last_week=last))
    out = pd.concat(parts, ignore_index=True)
    return out[["hours", "first_week", "last_week", *place, "customers", "repeat_customers"]]


def headline(om, store_nights, experiment, cost):
    """Every number in the CFO answer, from the same tables as the M2 and M4 reports."""
    since = om[om["since_launch"]]
    night, day = since[since["is_night"]], since[~since["is_night"]]
    store_cost = cost["night_store_cost_per_store_per_night_inr"]
    before_store = (night["contribution"] + night["store_cost"]).mean()
    freq, pol = experiment["effects"]["frequency"], experiment["policy"]
    return {
        "launch_week": int(since["week"].min()),
        "margin_rate": cost["gross_margin_on_goods"],
        "promised_minutes": {name: sorted(rows["promised_minutes"].unique().tolist()) for name, rows in (("night", night), ("day", day))},
        "night_margin": night["contribution"].mean(),
        "day_margin": day["contribution"].mean(),
        "night_total": night["contribution"].sum(),
        "night_margin_before_store": before_store,
        "store_cost_per_store_night": store_cost,
        "store_nights": len(store_nights),
        "break_even_orders": store_cost / before_store,
        "actual_orders": store_nights["night_orders"].mean(),
        "free_orders_per_user": freq["free_delivery"],
        "control_orders_per_user": freq["control"],
        "lift_pct": freq["lift_pct"],
        "lift_ci_pct": freq["lift_ci_pct"],
        "break_even_lift_pct": pol["break_even_lift_pct"],
        "free_delivery_change": pol["pnl_change"],
        "fee": pol["fee"],
        "bridge": pol["bridge_rupees"],
        "weekly_lift": [{"week": w["week"], "starts": w["starts"], "lift_pct": w["lift_pct"],
                         "low": w["lift_ci_pct"][0], "high": w["lift_ci_pct"][1]} for w in experiment["novelty"]["weeks"]],
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    om = pd.read_parquet(CLEAN / "order_margin.parquet")
    store_nights = pd.read_parquet(CLEAN / "store_nights.parquet")
    experiment = json.loads((REPORT / "experiment_results.json").read_text())

    daily, repeat = orders_by_day(om), repeat_counts(om)
    assert daily["orders"].sum() == len(om)
    daily.to_parquet(OUT / "orders_by_day.parquet", index=False)
    repeat.to_parquet(OUT / "repeat_rate.parquet", index=False)
    top = headline(om, store_nights, experiment, load_cost_sheet())
    (OUT / "headline.json").write_text(json.dumps(top, indent=1) + "\n")

    print(f"orders_by_day: {len(daily):,} rows for {daily['orders'].sum():,} orders; repeat_rate: {len(repeat):,} rows")


if __name__ == "__main__":
    main()
