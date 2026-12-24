"""Zippto Night Owl dashboard (M5).

Reads the three small files in app/data/, written by src/dashboard_data.py.
Every rate is computed after filtering: add up the sums first, divide once at the end.

Run locally: make dashboard
"""

import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

DATA = Path(__file__).resolve().parent / "data"
REPO = "https://github.com/Parth-KG/zippto-night-owl"

NIGHT, ALL_HOURS, DAY = "Night 00-04", "All hours", "Day (all other hours)"
HOURS = [ALL_HOURS, NIGHT, DAY, "Morning 06-12", "Afternoon 12-17", "Evening 17-22", "Late evening 22-24"]
ALL_CITIES, ALL_STORES = "All cities", "All stores"
GROUPS = {"Both groups": None, "Free delivery": "free_delivery", "Control (pays the fee)": "control"}
GROUP_NAMES = {code: name for name, code in GROUPS.items() if code}
NOT_AVAILABLE = "not available for this filter"

BLUE, LIGHT_BLUE, GRAY = "#257de0", "#cce3fd", "#666666"
MARGIN, MARGIN_BEFORE = "Margin per order (Rs)", "Margin before store cost (Rs)"
METRICS = {"Orders": ",.0f", "GMV (Rs)": ",.0f", "AOV (Rs)": ",.2f", MARGIN: ",.2f", "Repeat rate (%)": ".2f", "On-time (%)": ".2f"}
FORMATS = {**METRICS, MARGIN_BEFORE: ",.2f"}

st.set_page_config(page_title="Zippto Night Owl", page_icon="🌙", layout="wide")


# ---------- data ----------

@st.cache_data
def load():
    daily = pd.read_parquet(DATA / "orders_by_day.parquet")
    repeat = pd.read_parquet(DATA / "repeat_rate.parquet")
    top = json.loads((DATA / "headline.json").read_text())
    return daily, repeat, top


def pick(daily, city, store, hours, weeks, group):
    """The rows that match the filters."""
    keep = daily["week"].between(*weeks)
    if city != ALL_CITIES:
        keep &= daily["city"] == city
    if store != ALL_STORES:
        keep &= daily["store_id"] == store
    if hours == DAY:
        keep &= daily["hour_band"] != NIGHT
    elif hours != ALL_HOURS:
        keep &= daily["hour_band"] == hours
    if group:
        keep &= daily["experiment_group"] == group
    return daily[keep]


def repeat_rate(repeat, city, store, hours, weeks, group):
    """Of the customers who ordered inside this filter, the % who ordered 2 or more times.

    Looked up, never added over weeks, hours or stores. Returns None if this
    combination was not precomputed, so the page can say so.
    """
    keep = ((repeat["hours"] == hours) & (repeat["first_week"] == weeks[0]) & (repeat["last_week"] == weeks[1])
            & (repeat["store_id"] == store))
    if city != ALL_CITIES:
        keep &= repeat["city"] == city
    if group:
        keep &= repeat["experiment_group"] == group
    rows = repeat[keep]
    if rows["customers"].sum() == 0:
        return None
    return 100 * rows["repeat_customers"].sum() / rows["customers"].sum()


def measures(rows, include_store_cost):
    """Orders, GMV, AOV, margin per order and on-time % for each row of sums."""
    margin = rows["goods_margin"] + rows["delivery_fee"] - rows["rider_cost"] - rows["packaging_cost"]
    if include_store_cost:
        margin = margin - rows["store_cost"]
    return pd.DataFrame({
        "Orders": rows["orders"],
        "GMV (Rs)": rows["gmv"],
        "AOV (Rs)": rows["gmv"] / rows["orders"],
        MARGIN if include_store_cost else MARGIN_BEFORE: margin / rows["orders"],
        "On-time (%)": 100 * rows["on_time_orders"] / rows["orders"],
        "Net GMV (Rs)": rows["gmv"] - rows["refund_amount"],
        "Refund rate (%)": 100 * rows["refund_amount"] / rows["gmv"],
    })


def breakdown(rows, by, include_store_cost, repeat_for):
    """One line per value of `by`. `repeat_for(value)` looks up that line's repeat rate."""
    sums = rows.groupby(by, observed=True).sum(numeric_only=True)
    out = measures(sums, include_store_cost)
    out.insert(4, "Repeat rate (%)", pd.array([repeat_for(value) for value in out.index], dtype="Float64"))
    return out.reset_index()


def show(value, metric):
    return NOT_AVAILABLE if value is None or pd.isna(value) else f"{round(value, 2) + 0.0:{FORMATS[metric]}}"


def bars(table, x, metric, title, order=None):
    base = alt.Chart(table).encode(
        x=alt.X(f"{x}:N", sort=order, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y(f"{metric}:Q", title=metric, axis=alt.Axis(format="~s" if metric == "GMV (Rs)" else ",.2~f", tickCount=5)),
        tooltip=[alt.Tooltip(f"{x}:N"), *(alt.Tooltip(f"{m}:Q", format=f) for m, f in FORMATS.items() if m in table)])
    return base.mark_bar(color=BLUE, cornerRadiusEnd=4, size=26).properties(height=280, title=title)


def tile_row():
    """Tiles side by side that wrap to a new line in a narrow window, so no number is cut off."""
    return st.container(horizontal=True, gap="large")


# ---------- the CFO answer ----------

def cfo_answer(top):
    night_ok, free_ok = top["night_margin"] > 0, top["free_delivery_change"] > 0
    first, last = top["weekly_lift"][0], top["weekly_lift"][-1]
    st.subheader(f"The answer: night orders {'make' if night_ok else 'lose'} money, and free delivery "
                 f"{'pays for itself' if free_ok else 'makes it worse'}")
    a, b, c = st.columns(3, border=True)

    with a:
        st.markdown("**Margin per order since launch**")
        tiles = tile_row()
        tiles.metric("Night", f"Rs {top['night_margin']:,.2f}", width="content")
        tiles.metric("Day", f"Rs {top['day_margin']:,.2f}", width="content")
        st.write(f"A night order makes Rs {top['night_margin_before_store']:.2f} before the cost of keeping the store open at "
                 f"night. That cost turns it into a loss: Rs {top['night_total']:,.0f} in total since launch.")

    with b:
        st.markdown("**Orders per store per night**")
        tiles = tile_row()
        tiles.metric("Needed to break even", f"about {top['break_even_orders']:.0f}", width="content")
        tiles.metric("Actual average", f"{top['actual_orders']:.1f}", width="content")
        st.write(f"Each open store costs Rs {top['store_cost_per_store_night']:,.0f} a night whether or not orders come in. "
                 f"The average is over {top['store_nights']:,} store-nights.")

    with c:
        st.markdown("**Free night delivery**")
        tiles = tile_row()
        tiles.metric("Lift in night orders", f"{top['lift_pct']:.2f}%", width="content")
        tiles.metric("Change in night profit", f"Rs {top['free_delivery_change']:,.0f}", width="content")
        st.write(f"The change compares everyone getting it with no one getting it. The lift faded from {first['lift_pct']:.1f}% in launch week to {round(last['lift_pct'], 1) + 0.0:.1f}% in the last week. "
                 f"It would need to be {top['break_even_lift_pct']:.1f}% to pay for the Rs {top['fee']:.0f} fee given up.")

    with st.expander("See the fading lift and where the money goes"):
        left, right = st.columns([3, 2])
        lift = pd.DataFrame(top["weekly_lift"])
        x = alt.X("starts:N", sort=list(lift["starts"]), title="week starting", axis=alt.Axis(labelAngle=0))
        tips = [alt.Tooltip("starts:N", title="Week starting"), alt.Tooltip("lift_pct:Q", title="Lift (%)", format=".1f"),
                alt.Tooltip("low:Q", title="95% CI low", format=".1f"), alt.Tooltip("high:Q", title="95% CI high", format=".1f")]
        base = alt.Chart(lift).encode(x=x, tooltip=tips)
        zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color=GRAY).encode(y="y:Q")
        band = base.mark_area(color=LIGHT_BLUE, opacity=0.7).encode(y=alt.Y("low:Q", title="lift in night orders per user (%)"), y2="high:Q")
        line = base.mark_line(color=BLUE, strokeWidth=2, point=alt.OverlayMarkDef(size=70, color=BLUE)).encode(y="lift_pct:Q")
        left.altair_chart((band + zero + line).properties(height=300, title="Free delivery's lift over control, by week (band: 95% CI)"),
                          width="stretch")
        names = {"fee_given_up": f"Rs {top['fee']:.0f} fee given up", "extra_orders": "Margin on the extra orders",
                 "basket": "Basket size difference", "promo": "Promo discount difference",
                 "rider_and_packaging": "Rider and packaging", "store_cost_saving": "Saving on store cost"}
        bridge = [(names[k], v) for k, v in top["bridge"].items()] + [("Total change", sum(top["bridge"].values()))]
        right.markdown("**Night profit if everyone had free delivery, against no one**")
        right.dataframe(pd.DataFrame(bridge, columns=["cause", "Rs"]), hide_index=True, width="stretch",
                        column_config={"Rs": st.column_config.NumberColumn(format="%,d")})
        right.caption(f"Over the weeks since launch. The basket and promo lines are within chance. "
                      f"Night orders per user: {top['free_orders_per_user']:.4f} with free delivery, {top['control_orders_per_user']:.4f} in control.")


# ---------- drill-down ----------

def city_changed():
    st.session_state["store"] = ALL_STORES


def row_clicked(table_key, field, values):
    """A click on a city row opens its stores; a click on a store row opens that store."""
    rows = st.session_state[table_key].selection.rows
    if rows:
        st.session_state[field] = values[rows[0]]


# ---------- the page ----------

daily, repeat, top = load()
launch_week, last_week = top["launch_week"], int(daily["week"].max())
week_starts = daily.groupby("week")["date"].min().dt.strftime("%d %b")

st.title("Zippto Night Owl")
st.caption(f"Are late-night orders making or losing money? Delivered orders, {daily['date'].min():%d %b} to {daily['date'].max():%d %b %Y}. "
           f"Night is 00:00 to 04:00 IST. Night delivery launched on {week_starts[launch_week]} (week {launch_week}).")
cfo_answer(top)

st.subheader("Explore the numbers")
f1, f2, f3, f4, f5 = st.columns([2, 2, 2, 3, 2])
city = f1.selectbox("City", [ALL_CITIES, *sorted(daily["city"].unique())], key="city", on_change=city_changed)
stores = [] if city == ALL_CITIES else sorted(daily.loc[daily["city"] == city, "store_id"].unique())
store = f2.selectbox("Store", [ALL_STORES, *stores], key="store", disabled=not stores,
                     help="Pick a city first, or click a row in the table below.")
hours = f3.selectbox("Hour band", HOURS, key="hours")
weeks = f4.slider("Weeks", int(daily["week"].min()), last_week, (launch_week, last_week), key="weeks",
                  help=f"Weeks {launch_week} to {last_week} are since launch.")
group = GROUPS[f5.selectbox("Experiment group", list(GROUPS), key="group")]

rows = pick(daily, city, store, hours, weeks, group)
st.caption(f"Showing weeks {weeks[0]} to {weeks[1]} (from {week_starts[weeks[0]]})"
           + (", since launch." if weeks == (launch_week, last_week) else "."))
if rows.empty:
    st.info(f"No orders match these filters. Night delivery only exists from week {launch_week}, and only some stores open at night.")
    st.stop()

# The store cost is shared by both groups, so it is left out when one group is picked.
with_store_cost = group is None
name = {MARGIN: MARGIN if with_store_cost else MARGIN_BEFORE}  # the label follows the number
total = measures(rows.sum(numeric_only=True).to_frame().T, with_store_cost).iloc[0].to_dict()
total["Repeat rate (%)"] = repeat_rate(repeat, city, store, hours, weeks, group)
tiles = tile_row()
for metric in METRICS:
    metric = name.get(metric, metric)
    tiles.metric(metric, show(total[metric], metric), width="content")
if not with_store_cost:
    st.caption("Margin is before night store cost here: that cost is fixed and shared by both groups, so it is not split between them.")

metric = st.segmented_control("Show in the charts", list(METRICS), default="Orders", key="metric", format_func=lambda m: name.get(m, m))
metric = name.get(metric, metric or "Orders")
by_week = breakdown(rows, "week", with_store_cost, lambda w: repeat_rate(repeat, city, store, hours, (w, w), group))
by_week["Week starting"] = by_week["week"].map(week_starts)

if city == ALL_CITIES:
    place, place_name, field = "city", "City", "city"
    place_rows, place_title = rows, "By city"
    place_repeat = lambda c: repeat_rate(repeat, c, ALL_STORES, hours, weeks, group)
else:
    place, place_name, field = "store_id", "Store", "store"
    place_rows, place_title = pick(daily, city, ALL_STORES, hours, weeks, group), f"Stores in {city}"
    place_repeat = lambda s: repeat_rate(repeat, city, s, hours, weeks, group)
by_place = breakdown(place_rows, place, with_store_cost, place_repeat).rename(columns={place: place_name})

left, right = st.columns(2)
left.altair_chart(bars(by_week, "Week starting", metric, f"{metric} by week", list(by_week["Week starting"])), width="stretch")
right.altair_chart(bars(by_place, place_name, metric, f"{metric} by {place_name.lower()}" + ("" if city == ALL_CITIES else f", {city}")), width="stretch")

table_format = {m: st.column_config.NumberColumn(format="%,.2f" if m != "Orders" else "%,d")
                for m in [*FORMATS, "Net GMV (Rs)", "Refund rate (%)"]}
st.markdown(f"**{place_title}** (click the box at the start of a row to {'see its stores' if city == ALL_CITIES else 'open that store'})")
table_key = f"places_{city}"
st.dataframe(by_place, hide_index=True, width="stretch", column_config=table_format, key=table_key, selection_mode="single-row",
             on_select=lambda: row_clicked(table_key, field, list(by_place[place_name])))

tab_hours, tab_groups, tab_weeks = st.tabs(["By hour band", "By experiment group", "By week"])
with tab_hours:
    t = breakdown(rows, "hour_band", with_store_cost, lambda h: repeat_rate(repeat, city, store, h, weeks, group))
    st.dataframe(t.rename(columns={"hour_band": "Hour band"}), hide_index=True, width="stretch", column_config=table_format)
with tab_groups:
    t = breakdown(rows, "experiment_group", False, lambda g: repeat_rate(repeat, city, store, hours, weeks, g))
    t["experiment_group"] = t["experiment_group"].map(GROUP_NAMES)
    st.dataframe(t.rename(columns={"experiment_group": "Experiment group"}), hide_index=True, width="stretch", column_config=table_format)
    st.caption("Margin is before night store cost, which is fixed and shared by both groups.")
with tab_weeks:
    t = by_week.rename(columns={"week": "Week"})
    st.dataframe(t[["Week", "Week starting", *[c for c in t.columns if c not in ("Week", "Week starting")]]],
                 hide_index=True, width="stretch", column_config=table_format)

with st.expander("How the numbers are defined"):
    promised = {period: " or ".join(map(str, minutes)) for period, minutes in top["promised_minutes"].items()}
    st.markdown(f"""
- **Margin per order** = {top["margin_rate"]:.0%} x (GMV - discount) + delivery fee - rider cost - packaging - night store cost.
- **Night store cost** is fixed per open store per night and shared equally by that night's orders.
- **Repeat rate**: of the customers who ordered inside the current filter, the % who placed 2 or more orders inside it. A longer period gives people more time to reorder. For one store it counts orders at that store only, so it is lower than the city's: most customers use several stores.
- **On-time**: delivered within the promised minutes ({promised["day"]} by day, {promised["night"]} at night).
- **Net GMV** = GMV minus refunds. Refunds are not part of the margin.
- Code, queries and the full report: [{REPO.removeprefix('https://')}]({REPO})
""")
