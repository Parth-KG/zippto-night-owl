"""Contribution margin per order (M2).

    net revenue   = gross margin on goods x (GMV - discount) + delivery fee
    contribution  = net revenue - rider cost (by IST hour) - packaging - night store cost

The constants come from data/raw/cost_sheet.json and cost_rider_by_hour.csv.

Night store cost: every night-enabled store pays a fixed cost for every night
(00:00 to 04:00 IST) since launch, whether or not it got orders. The list of
store-nights is built from the calendar, not from the orders, so a night with no
orders still counts. Each night order carries two parts of this cost:
  1. its equal share of its own store-night's cost, and
  2. its equal share of the cost of its city's store-nights that had no orders.
So the store cost on all night orders adds up to the full cost of every store-night.

Refunds are not part of the margin (the cost sheet formula leaves them out); the
report shows two refund-adjusted versions as a sensitivity.

Outputs
- data/clean/order_margin.parquet   one row per delivered order with every cost line
- data/clean/store_nights.parquet   one row per night-enabled store per night since launch
- report/economics.md               the M2 tables
- report/economics_results.json     the same numbers, for the report and the CFO memo
"""

import numpy as np
import pandas as pd

from clean import CLEAN, LAUNCH, REPORT, WEEK1_START
from load import load_cost_sheet, rounded, save_results

# Hour bands. The edges follow the rider-cost tiers (00-04, 04-06 and 22-24 cost
# more than 06-22). There are no orders between 04:00 and 06:00.
BAND_EDGES = [0, 4, 6, 12, 17, 22, 24]
BAND_NAMES = ["Night 00-04", "No orders 04-06", "Morning 06-12", "Afternoon 12-17",
              "Evening 17-22", "Late evening 22-24"]


def add_hour_band(df):
    df["hour_band"] = pd.cut(df["hour_ist"], bins=BAND_EDGES, right=False, labels=BAND_NAMES)
    return df


def build_store_nights(orders, stores, cost):
    """One row per night-enabled store per night since launch, from the calendar."""
    last_night = orders["order_date_ist"].max()
    nights = pd.DataFrame({"night_date": pd.date_range(LAUNCH, last_night, freq="D")})
    grid = stores.loc[stores["night_enabled"], ["store_id", "city"]].merge(nights, how="cross")

    night_orders = (
        orders[orders["is_night"] & orders["since_launch"]]
        .groupby(["store_id", "order_date_ist"]).size()
        .rename("night_orders").reset_index()
        .rename(columns={"order_date_ist": "night_date"})
    )
    sn = grid.merge(night_orders, on=["store_id", "night_date"], how="left")
    sn["night_orders"] = sn["night_orders"].fillna(0).astype(int)
    sn["store_cost"] = cost["night_store_cost_per_store_per_night_inr"]
    sn["week"] = (sn["night_date"] - WEEK1_START).dt.days // 7 + 1
    return sn


def build_order_margin(orders, store_nights, rider_cost, experiment, cost):
    o = orders.merge(rider_cost.rename(columns={"hour": "hour_ist", "rider_cost_per_order": "rider_cost"}),
                     on="hour_ist", how="left")
    assert o["rider_cost"].notna().all(), "an order hour has no rider cost"
    o = o.merge(experiment[["customer_id", "experiment_group"]], on="customer_id", how="left")

    o["goods_margin"] = cost["gross_margin_on_goods"] * (o["gmv"] - o["discount"])
    o["net_revenue"] = o["goods_margin"] + o["delivery_fee"]
    o["packaging_cost"] = cost["packaging_cost_per_order"]

    # Part 1: equal share of the order's own store-night.
    sn = store_nights[store_nights["night_orders"] > 0].copy()
    sn["store_cost_own_night"] = sn["store_cost"] / sn["night_orders"]
    sn = sn.rename(columns={"night_date": "order_date_ist"})[["store_id", "order_date_ist", "store_cost_own_night"]]
    sn["is_night"] = True
    o = o.merge(sn, on=["store_id", "order_date_ist", "is_night"], how="left")
    o["store_cost_own_night"] = o["store_cost_own_night"].fillna(0.0)

    # Part 2: equal share of the city's store-nights that had no orders.
    empty_cost = store_nights[store_nights["night_orders"] == 0].groupby("city")["store_cost"].sum()
    city_night_orders = o[o["is_night"] & o["since_launch"]].groupby("city").size()
    share = (empty_cost / city_night_orders).reindex(city_night_orders.index).fillna(0.0)
    o["store_cost_empty_nights"] = np.where(o["is_night"] & o["since_launch"], o["city"].map(share).fillna(0.0), 0.0)

    o["store_cost"] = o["store_cost_own_night"] + o["store_cost_empty_nights"]
    o["contribution"] = o["net_revenue"] - o["rider_cost"] - o["packaging_cost"] - o["store_cost"]
    o["period"] = np.where(o["is_night"], "night", "day")
    return add_hour_band(o)


def per_order(df, by):
    """Average of every money line per order, grouped by `by`."""
    cols = ["gmv", "discount", "goods_margin", "delivery_fee", "net_revenue",
            "rider_cost", "packaging_cost", "store_cost", "contribution"]
    t = df.groupby(by, observed=True)[cols].mean()
    t.insert(0, "orders", df.groupby(by, observed=True).size())
    return t


def md_table(df, money_cols=(), pct_cols=(), int_cols=()):
    df = df.reset_index()
    out = ["| " + " | ".join(str(c) for c in df.columns) + " |",
           "|" + "|".join("---:" if c in (*money_cols, *pct_cols, *int_cols) else "---" for c in df.columns) + "|"]
    for _, row in df.iterrows():
        cells = []
        for c in df.columns:
            v = row[c]
            if c in money_cols:
                cells.append(f"{round(v, 2) + 0.0:,.2f}")  # + 0.0 turns -0.00 into 0.00
            elif c in pct_cols:
                cells.append(f"{round(v, 2) + 0.0:.2f}%")
            elif c in int_cols:
                cells.append(f"{int(v):,}")
            else:
                cells.append(str(v))
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def main():
    cost = load_cost_sheet()
    orders = pd.read_parquet(CLEAN / "orders.parquet")
    stores = pd.read_parquet(CLEAN / "stores.parquet")
    rider_cost = pd.read_parquet(CLEAN / "rider_cost_by_hour.parquet")
    experiment = pd.read_parquet(CLEAN / "experiment_assignment.parquet")
    for col in ("created_at_ist", "order_date_ist"):
        orders[col] = orders[col].astype("datetime64[ns]")

    store_nights = build_store_nights(orders, stores, cost)
    om = build_order_margin(orders, store_nights, rider_cost, experiment, cost)

    total_store_cost = store_nights["store_cost"].sum()
    assert np.isclose(om["store_cost"].sum(), total_store_cost), "store cost does not add up"
    assert (om.loc[~om["is_night"], "store_cost"] == 0).all()

    om.to_parquet(CLEAN / "order_margin.parquet", index=False)
    store_nights.to_parquet(CLEAN / "store_nights.parquet", index=False)
    write_report(om, store_nights, stores, cost)


def write_report(om, sn, stores, cost):
    g = cost["gross_margin_on_goods"]
    pk = cost["packaging_cost_per_order"]
    sl = om[om["since_launch"]].copy()
    night, day = sl[sl["is_night"]], sl[~sl["is_night"]]
    pp = per_order(sl, "period").loc[["night", "day"]]
    n_cm, d_cm = pp.loc["night", "contribution"], pp.loc["day", "contribution"]
    n_before_store = n_cm + pp.loc["night", "store_cost"]

    # Store-nights.
    n_nights = sn["night_date"].nunique()
    n_stores = sn["store_id"].nunique()
    empty = sn[sn["night_orders"] == 0]
    non_night_store = (om["is_night"] & ~om["store_id"].isin(stores.loc[stores["night_enabled"], "store_id"])).sum()
    orders_04_06 = int(((om["hour_ist"] >= 4) & (om["hour_ist"] < 6)).sum())

    # Gap between a night and a day order, split into its causes.
    fee = night.groupby("experiment_group")["delivery_fee"].mean()
    fee["day"] = day["delivery_fee"].mean()
    promo_night = ", ".join(sorted(night["promo_code"].dropna().unique()))
    promo_day = ", ".join(sorted(day["promo_code"].dropna().unique()))
    gap = pd.Series({
        f"Basket size ({g:.0%} of the GMV difference)": g * (pp.loc["night", "gmv"] - pp.loc["day", "gmv"]),
        f"Promo discount ({g:.0%} of the discount difference; {promo_night} at night, {promo_day} by day)":
            -g * (pp.loc["night", "discount"] - pp.loc["day", "discount"]),
        f"Delivery fee (night: {fee['control']:.0f} control, {fee['free_delivery']:.0f} free delivery; day: {fee['day']:.0f})":
            pp.loc["night", "delivery_fee"] - pp.loc["day", "delivery_fee"],
        "Rider cost (night hours vs day hours)": -(pp.loc["night", "rider_cost"] - pp.loc["day", "rider_cost"]),
        "Packaging (same for every order)": -(pp.loc["night", "packaging_cost"] - pp.loc["day", "packaging_cost"]),
        "Night store cost per order": -(pp.loc["night", "store_cost"] - pp.loc["day", "store_cost"]),
    })
    assert np.isclose(gap.sum(), n_cm - d_cm)
    gap_sorted = gap.reindex(gap.abs().sort_values(ascending=False).index)

    waterfall = pp[["gmv", "discount", "goods_margin", "delivery_fee", "net_revenue",
                    "rider_cost", "packaging_cost", "store_cost", "contribution"]].T
    waterfall["night minus day"] = waterfall["night"] - waterfall["day"]
    waterfall.index = ["GMV", "Discount", f"Goods margin ({g:.0%} of GMV - discount)", "Delivery fee",
                       "Net revenue", "Rider cost", "Packaging", "Night store cost", "Contribution margin"]
    waterfall.index.name = "per order, since launch"

    # By hour band and city.
    band = per_order(sl, "hour_band").rename_axis("hour band")
    band["share of orders"] = 100 * band["orders"] / band["orders"].sum()
    band = band[["orders", "share of orders", "gmv", "net_revenue", "rider_cost", "store_cost", "contribution"]]
    band.columns = ["orders", "share of orders", "AOV (GMV)", "net revenue", "rider cost", "store cost", "margin per order"]

    city = per_order(night, "city")[["orders", "store_cost", "contribution"]].rename(
        columns={"orders": "night orders", "store_cost": "night store cost per order", "contribution": "night margin per order"})
    city["day orders"] = per_order(day, "city")["orders"]
    city["day margin per order"] = per_order(day, "city")["contribution"]
    per_sn = sn.groupby("city")["night_orders"].mean()
    city.insert(1, "night orders per store-night", per_sn)
    city = city.sort_values("night margin per order")
    # Orders a store-night needs before its fixed cost is covered by the margin made before store cost.
    before_store = (night["contribution"] + night["store_cost"]).mean()
    break_even = cost["night_store_cost_per_store_per_night_inr"] / before_store
    worst_city = city.index[0]

    city_band = sl.pivot_table(index="city", columns="hour_band", values="contribution", aggfunc="mean", observed=True)
    city_band = city_band.loc[city.index]

    # Where the night loss comes from: totals by city, and every store on its own.
    def night_totals(by):
        g_ = night.assign(before=night["contribution"] + night["store_cost"]).groupby(by)
        t = g_[["before", "store_cost", "contribution"]].sum()
        t.insert(0, "orders", g_.size())
        t["orders_per_store_night"] = t["orders"] / sn.groupby(by).size()
        t["margin_per_order"] = t["contribution"] / t["orders"]
        return t

    city_total = night_totals("city").loc[city.index]
    city_total["share_of_loss"] = 100 * city_total["contribution"] / city_total["contribution"].sum()
    store = night_totals(["city", "store_id"]).sort_values("margin_per_order").reset_index()
    ct = city_total[["orders", "before", "store_cost", "contribution", "share_of_loss"]].copy()
    ct.columns = ["night orders", "margin before store cost", "night store cost", "night result", "share of the loss"]
    st = store[["store_id", "city", "orders", "orders_per_store_night", "margin_per_order", "contribution"]].set_index("store_id")
    st.columns = ["city", "night orders", "night orders per store-night", "night margin per order", "night result"]
    st.index.name = "store"
    above = store[store["margin_per_order"] >= 0]

    by_group = per_order(night, "experiment_group").rename_axis("experiment group")[["orders", "delivery_fee", "net_revenue", "contribution"]]
    by_group.columns = ["night orders", "delivery fee", "net revenue", "margin per order"]

    # Refund sensitivity (A is the answer; B and C are what-ifs).
    def refund_view(df):
        a = df["contribution"].mean()
        b = (df["contribution"] - g * df["refund_amount"]).mean()
        c = (df["contribution"] - df["refund_amount"]).mean()
        return pd.Series({"A: cost sheet formula (answer)": a,
                          f"B: refund removes GMV before the {g:.0%}": b,
                          "C: whole refund lost as cash": c})
    sens = pd.DataFrame({"night": refund_view(night), "day": refund_view(day)})
    sens.index.name = "refund treatment"

    verdict = "margin-negative" if n_cm < 0 else "margin-positive"
    money = lambda v: f"{v:,.2f}"
    lines = [
        "# Unit economics (M2)",
        "",
        "Generated by `src/economics.py`. Every number comes from that script. All figures are for delivered "
        f"orders since launch ({LAUNCH:%d %b %Y}, 00:00 IST), in rupees per order unless stated.",
        "",
        "## Verdict",
        "",
        f"**Night orders are {verdict}: {money(n_cm)} per order, against {money(d_cm)} for a day order.** "
        f"Before the night store cost a night order makes {money(n_before_store)}; the store cost of "
        f"{money(pp.loc['night', 'store_cost'])} per order turns it {'negative' if n_cm < 0 <= n_before_store else 'further down'}. "
        f"Across {len(night):,} night orders that is {money(n_cm * len(night))} in total, "
        f"against {money(d_cm * len(day))} from {len(day):,} day orders.",
        "",
        "## Formula",
        "",
        "```",
        f"net revenue   = {g:.0%} x (GMV - discount) + delivery fee",
        f"contribution  = net revenue - rider cost (by IST hour) - packaging ({pk:,.2f}) - night store cost",
        "```",
        "",
        "- Rider cost per order by the IST hour the order was placed, from `cost_rider_by_hour.csv`.",
        f"- The free-delivery group's waived fee is already in the data (fee {fee['free_delivery']:.0f}), so it lowers net revenue directly.",
        "- Refunds are not in the formula; the refund sensitivity below shows what they would change.",
        "",
        "## Night store cost",
        "",
        f"- {n_stores} night-enabled stores x {n_nights} nights "
        f"({sn['night_date'].min():%d %b} to {sn['night_date'].max():%d %b}) = **{len(sn):,} store-nights**, "
        f"at {money(cost['night_store_cost_per_store_per_night_inr'])} each = **{money(sn['store_cost'].sum())}**.",
        f"- Store-nights with zero orders: **{len(empty):,}**, costing **{money(empty['store_cost'].sum())}**. "
        "The store-night list is built from the calendar, not from the orders, so these would still be charged "
        "(to the night orders of the same city).",
        f"- Night orders per store-night: min {sn['night_orders'].min()}, median {sn['night_orders'].median():.0f}, "
        f"max {sn['night_orders'].max()}.",
        f"- Each store-night's cost is shared equally by its orders: on average {money(pp.loc['night', 'store_cost'])} "
        "per night order.",
        f"- Night orders from stores that are not night-enabled: **{non_night_store:,}**.",
        f"- Orders placed between 04:00 and 06:00 IST: **{orders_04_06:,}** (stores are closed then).",
        "",
        "## Night vs day, per order",
        "",
        md_table(waterfall, money_cols=("night", "day", "night minus day")),
        "",
        "### What drives the gap",
        "",
        f"A night order earns {money(abs(n_cm - d_cm))} {'less' if n_cm < d_cm else 'more'} than a day order. "
        "Each line is the night value minus the day value; largest first:",
        "",
        md_table(gap_sorted.rename("effect per order").rename_axis("cause").to_frame(), money_cols=("effect per order",)),
        "",
        "## By hour band",
        "",
        md_table(band, money_cols=("AOV (GMV)", "net revenue", "rider cost", "store cost", "margin per order"),
                 pct_cols=("share of orders",), int_cols=("orders",)),
        "",
        f"No orders fall in 04:00 to 06:00, so that band is not shown.",
        "",
        "## By city",
        "",
        md_table(city, money_cols=("night orders per store-night", "night store cost per order", "night margin per order", "day margin per order"),
                 int_cols=("night orders", "day orders"), pct_cols=()),
        "",
        f"The store cost is fixed per store-night, so it weighs most where a store gets few night orders. "
        f"Before store cost a night order makes {money(before_store)}, so a store-night needs about "
        f"**{break_even:,.0f} orders** to cover its {money(cost['night_store_cost_per_store_per_night_inr'])}; "
        f"the average store-night gets {sn['night_orders'].mean():,.1f}.",
        "",
        f"Most negative margin per night order: **{worst_city}** ({money(city.iloc[0]['night margin per order'])}).",
        "",
        "### Where the night loss comes from",
        "",
        "Totals in rupees since launch:",
        "",
        md_table(ct, money_cols=("margin before store cost", "night store cost", "night result"),
                 int_cols=("night orders",), pct_cols=("share of the loss",)),
        "",
        "Every city's night orders make money before the store cost. Closing a store at night saves money only if its "
        "store cost stops too.",
        "",
        "### Night margin by store",
        "",
        md_table(st, money_cols=("night orders per store-night", "night margin per order", "night result"), int_cols=("night orders",)),
        "",
        f"{len(above)} of {len(store)} night stores covers its cost: {', '.join(above['store_id']) or 'none'}.",
        "",
        "### Margin per order by city and hour band",
        "",
        md_table(city_band, money_cols=tuple(city_band.columns)),
        "",
        "## Night orders by experiment group",
        "",
        md_table(by_group, money_cols=("delivery fee", "net revenue", "margin per order"), int_cols=("night orders",)),
        "",
        "Margin per order only; the effect of free delivery on how many night orders people place is in the "
        "experiment readout (M4).",
        "",
        "## Refund sensitivity",
        "",
        md_table(sens, money_cols=("night", "day")),
        "",
        f"Refunds lower both margins but do not change the sign of either.",
    ]
    if (sens["night"] < 0).all() != (sens["night"].iloc[0] < 0) or (sens["day"] > 0).all() != (sens["day"].iloc[0] > 0):
        lines[-1] = "Refund treatment changes the sign of at least one margin; see the table."
    (REPORT / "economics.md").write_text("\n".join(lines) + "\n")

    records = lambda df: df.astype({c: float for c in df.select_dtypes("number").columns}).to_dict("records")
    save_results(REPORT / "economics_results.json", rounded({
        "first_night": f"{sn['night_date'].min():%d %b %Y}", "last_night": f"{sn['night_date'].max():%d %b %Y}",
        "weeks": int(sn["week"].nunique()), "store_nights": len(sn),
        "store_cost_per_store_night": float(cost["night_store_cost_per_store_per_night_inr"]),
        "per_order": {period: pp.loc[period].to_dict() for period in ("night", "day")},
        "night_margin_before_store": float(before_store),
        "night_total": float(night["contribution"].sum()), "day_total": float(day["contribution"].sum()),
        "break_even_orders": float(break_even), "orders_per_store_night": float(sn["night_orders"].mean()),
        "drivers": gap_sorted.to_dict(),
        "bands": [{"band": b, "margin_per_order": float(m)} for b, m in band["margin per order"].items()],
        "cities": records(city_total.reset_index()),
        "stores": records(store),
    }))

    print(f"Night margin per order {money(n_cm)}, day {money(d_cm)}; worst city {worst_city}")
    print(f"Store-nights {len(sn):,}, zero-order {len(empty):,}, non-night-store night orders {non_night_store:,}, "
          f"orders 04-06 {orders_04_06:,}")
    print(gap_sorted.round(2).to_string())


if __name__ == "__main__":
    main()
