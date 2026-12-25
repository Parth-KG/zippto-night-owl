"""Clean orders.csv step by step and log the row counts of every step.

Outputs
- data/clean/orders.parquet       delivered orders, one row per order, refunds netted in
- data/clean/refunds.parquet      the refund rows, linked to their order
- data/clean/<table>.parquet      customers, experiment, stores, riders, rider cost
- report/cleaning_log.csv         one row per step (Q10 and Q11 are read from it)
- report/data_quality.md          the same log in words, plus the checks
"""

import pandas as pd

from load import (
    ROOT,
    load_customers,
    load_experiment,
    load_orders,
    load_rider_cost,
    load_riders,
    load_stores,
)

CLEAN = ROOT / "data" / "clean"
REPORT = ROOT / "report"

WEEK1_START = pd.Timestamp("2026-08-03 00:00:00")  # IST, Monday of week 1
LAUNCH = pd.Timestamp("2026-09-28 00:00:00")  # IST, night delivery starts (week 9)
NIGHT_END_HOUR = 4  # night = placed from 00:00:00 up to 03:59:59 IST

CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}


class StepLog:
    """Collects one row per cleaning step and prints it as it goes."""

    def __init__(self):
        self.rows = []

    def add(self, step_id, step, before, after, affected, why):
        self.rows.append({
            "step_no": len(self.rows) + 1,
            "step_id": step_id,
            "step": step,
            "rows_before": int(before),
            "rows_after": int(after),
            "rows_removed": int(before - after),
            "rows_affected": int(affected),
            "why": why,
        })
        print(f"{len(self.rows)}. {step:<46} {before:>8,} -> {after:>8,}   affected {affected:>7,}")

    def get(self, step_id):
        return next(r for r in self.rows if r["step_id"] == step_id)


def to_ist(created_at):
    """Return IST timestamps. 'Z' strings are UTC and get converted; the rest are already IST."""
    is_utc = created_at.str.endswith("Z")
    from_utc = (
        pd.to_datetime(created_at.where(is_utc), utc=True, format="ISO8601")
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    as_is = pd.to_datetime(created_at.where(~is_utc), format="%Y-%m-%d %H:%M:%S")
    ist = from_utc.astype("datetime64[s]").fillna(as_is.astype("datetime64[s]"))
    assert ist.notna().all(), "some timestamps could not be parsed"
    return ist, is_utc


def main():
    log = StepLog()
    df = load_orders()
    raw_columns = list(df.columns)

    # 1. Starting point.
    n = len(df)
    log.add("load", "Load raw orders.csv", n, n, 0,
            "Every row in the file: orders, refund rows, test orders and duplicates.")

    # 2. City names. Same city, many spellings ("Bombay", "mumbai", "bengaluru ").
    key = df["city"].str.strip().str.lower()
    unknown = sorted(set(key[~key.isin(CITY_MAP.keys())]))
    assert not unknown, f"unmapped city spellings: {unknown}"
    df["city_clean"] = key.map(CITY_MAP)
    n_spellings = df["city"].nunique()
    changed = int((df["city"] != df["city_clean"]).sum())
    log.add("city_names", "Standardise city names", n, n, changed,
            f"{n_spellings} spellings mapped to {df['city_clean'].nunique()} cities (trim spaces, lower-case, then map "
            f"aliases such as Bombay, BLR, Gurgaon, Hyd). No rows removed.")

    # 3. Time zones. legacy_pos writes UTC ('...T13:17:47Z'); the app writes IST.
    df["created_at_ist"], df["was_utc"] = to_ist(df["created_at"])
    assert (df["was_utc"] == (df["source_system"] == "legacy_pos")).all(), \
        "UTC format and legacy_pos source no longer line up"
    n_utc = int(df["was_utc"].sum())
    log.add("utc_to_ist", "Convert UTC timestamps to IST", n, n, n_utc,
            "Rows from legacy_pos are stamped in UTC. Add 5 h 30 min so every row is in IST "
            "before tagging night (00:00 to 04:00 IST is 18:30 to 22:30 UTC the day before).")

    # 4. Exact duplicates: all raw columns identical.
    before = len(df)
    exact = df.duplicated(subset=raw_columns, keep="first")
    df = df[~exact].copy()
    log.add("exact_duplicates", "Remove exact duplicate rows", before, len(df), int(exact.sum()),
            f"All {len(raw_columns)} raw columns match an earlier row: the same order written twice. Keep the first copy.")

    # 5. Near-duplicates: the same order once the city and time zone are fixed.
    match_on = [
        "order_id", "customer_id", "store_id", "rider_id", "city_clean", "created_at_ist",
        "status", "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes",
        "delivered_minutes", "is_test",
    ]
    before = len(df)
    near = df.duplicated(subset=match_on, keep="first")
    removed = df.loc[near, ["order_id", "city", "source_system"]]
    kept = df.loc[~near, ["order_id", "city", "source_system"]]
    pairs = removed.merge(kept, on="order_id", suffixes=("", "_kept"))
    city_diff = pairs["city"] != pairs["city_kept"]
    tz_diff = pairs["source_system"] != pairs["source_system_kept"]
    near_breakdown = {
        "city spelling only": int((city_diff & ~tz_diff).sum()),
        "UTC vs IST copy only": int((~city_diff & tz_diff).sum()),
        "both": int((city_diff & tz_diff).sum()),
    }
    df = df[~near].copy()
    assert df["order_id"].is_unique, "order_id still repeats after dedup"
    log.add("near_duplicates", "Remove near-duplicate rows", before, len(df), int(near.sum()),
            "Same order_id and same values once the city is standardised and the time is in IST; "
            "only the spelling or the time zone of the copy differed. Keep the first copy.")

    # 6. Test orders.
    before = len(df)
    test = df["is_test"]
    assert (test == (df["customer_id"] == "C_TEST_QA")).all()
    assert (test == df["order_id"].str.startswith("T")).all()
    test_gmv = sorted(df.loc[test, "gmv"].unique())
    df = df[~test].copy()
    log.add("test_orders", "Remove test orders", before, len(df), int(test.sum()),
            f"Rows with is_test = True. They all belong to customer C_TEST_QA (not in customers.csv), "
            f"have order ids starting with 'T' and GMV of {', '.join(f'{g:.2f}' for g in test_gmv)}.")

    # 7. Refunds: separate negative rows '<order_id>-R'. Move each onto its order.
    before = len(df)
    is_refund = df["status"] == "REFUNDED"
    refunds = df[is_refund].copy()
    orders = df[~is_refund].copy()
    assert refunds["order_id"].str.endswith("-R").all()
    assert (refunds["gmv"] < 0).all()
    refunds["parent_order_id"] = refunds["order_id"].str.removesuffix("-R")
    refunds["refund_amount"] = -refunds["gmv"]
    assert refunds["parent_order_id"].is_unique, "an order has more than one refund"
    assert refunds["parent_order_id"].isin(orders["order_id"]).all(), "refund without its order"
    orders = orders.merge(
        refunds[["parent_order_id", "refund_amount"]].rename(columns={"parent_order_id": "order_id"}),
        on="order_id", how="left",
    )
    orders["refund_amount"] = orders["refund_amount"].fillna(0.0)
    refunded = orders["refund_amount"] > 0
    assert (orders.loc[refunded, "status"] == "DELIVERED").all()
    assert (orders["refund_amount"] <= orders["gmv"] + 1e-9).all()
    n_full = int((orders.loc[refunded, "refund_amount"].round(2) == orders.loc[refunded, "gmv"].round(2)).sum())
    log.add("refunds", "Net refund rows into their orders", before, len(orders), int(refunded.sum()),
            f"A refund is not an order. Each REFUNDED row (id '<order_id>-R', negative GMV) is moved "
            f"onto its delivered order as refund_amount, then removed as a row. "
            f"{n_full:,} refunds are full and {int(refunded.sum()) - n_full:,} are partial; "
            f"fully refunded orders stay delivered orders with net GMV 0.")

    # 8. Keep delivered orders only.
    before = len(orders)
    delivered = orders["status"] == "DELIVERED"
    status_dropped = orders.loc[~delivered, "status"].value_counts().to_dict()
    orders = orders[delivered].copy()
    log.add("delivered_only", "Keep delivered orders only", before, len(orders), before - len(orders),
            "The questions are on delivered orders. Removed: "
            + ", ".join(f"{v:,} {k}" for k, v in status_dropped.items()) + ".")

    # Columns used by every later step.
    ts = orders["created_at_ist"]
    orders["order_date_ist"] = ts.dt.normalize()
    orders["hour_ist"] = ts.dt.hour
    orders["is_night"] = orders["hour_ist"] < NIGHT_END_HOUR
    orders["since_launch"] = ts >= LAUNCH
    orders["week"] = (ts - WEEK1_START).dt.days // 7 + 1
    orders["on_time"] = orders["delivered_minutes"] <= orders["promised_minutes"]
    orders["net_gmv"] = orders["gmv"] - orders["refund_amount"]
    orders = orders.rename(columns={"city": "city_raw", "created_at": "created_at_raw", "city_clean": "city"})
    orders = orders[[
        "order_id", "customer_id", "store_id", "rider_id", "city", "created_at_ist",
        "order_date_ist", "hour_ist", "is_night", "since_launch", "week",
        "status", "gmv", "discount", "delivery_fee", "promo_code", "refund_amount", "net_gmv",
        "promised_minutes", "delivered_minutes", "on_time",
        "source_system", "was_utc", "city_raw", "created_at_raw",
    ]].sort_values("created_at_ist").reset_index(drop=True)

    refunds = refunds.rename(columns={"city_clean": "city_std"})[[
        "order_id", "parent_order_id", "customer_id", "store_id", "city_std",
        "created_at_ist", "refund_amount", "source_system",
    ]].rename(columns={"city_std": "city"})

    checks, info = run_checks(orders)

    CLEAN.mkdir(parents=True, exist_ok=True)
    REPORT.mkdir(parents=True, exist_ok=True)
    orders.to_parquet(CLEAN / "orders.parquet", index=False)
    refunds.to_parquet(CLEAN / "refunds.parquet", index=False)
    load_customers().to_parquet(CLEAN / "customers.parquet", index=False)
    load_experiment().to_parquet(CLEAN / "experiment_assignment.parquet", index=False)
    load_stores().to_parquet(CLEAN / "stores.parquet", index=False)
    load_riders().to_parquet(CLEAN / "riders.parquet", index=False)
    load_rider_cost().to_parquet(CLEAN / "rider_cost_by_hour.parquet", index=False)
    pd.DataFrame(log.rows).to_csv(REPORT / "cleaning_log.csv", index=False)
    write_report(log, near_breakdown, checks, info)

    failed = [c for c in checks if c["found"] != 0]
    print(f"\n{len(orders):,} delivered orders written. Checks failed: {len(failed)}")
    if failed:
        raise SystemExit(f"failed checks: {[c['check'] for c in failed]}")


def run_checks(o):
    """Each check counts rows that break a rule. Every count should be 0."""
    stores = load_stores()
    riders = load_riders()
    customers = load_customers()
    experiment = load_experiment()
    m = (
        o.merge(stores.rename(columns={"city": "store_city"}), on="store_id", how="left")
        .merge(riders.rename(columns={"city": "rider_city"}), on="rider_id", how="left")
        .merge(experiment[["customer_id", "experiment_group"]], on="customer_id", how="left")
    )
    day_fee, control_fee, free_fee = 15.0, 25.0, 0.0
    expected_fee = pd.Series(day_fee, index=m.index)
    expected_fee[m["is_night"] & (m["experiment_group"] == "control")] = control_fee
    expected_fee[m["is_night"] & (m["experiment_group"] == "free_delivery")] = free_fee

    checks = [
        ("order_id repeats", o["order_id"].duplicated().sum()),
        ("order city differs from its store's city", (m["city"] != m["store_city"]).sum()),
        ("rider works in a different city from the store", (m["rider_city"] != m["store_city"]).sum()),
        ("GMV of zero or less", (o["gmv"] <= 0).sum()),
        ("discount below 0 or above GMV", ((o["discount"] < 0) | (o["discount"] > o["gmv"])).sum()),
        ("delivered order with no delivery time", o["delivered_minutes"].isna().sum()),
        ("refund larger than the order's GMV", (o["refund_amount"] > o["gmv"] + 1e-9).sum()),
        ("night order (00:00 to 04:00 IST) before launch", (o["is_night"] & ~o["since_launch"]).sum()),
        ("night order from a store that is not night-enabled", (m["is_night"] & ~m["night_enabled"]).sum()),
        (f"delivery fee breaks the rule (day {day_fee:.0f}, night control {control_fee:.0f}, night free_delivery {free_fee:.0f})",
         (m["delivery_fee"] != expected_fee).sum()),
        ("customer missing from customers.csv", (~o["customer_id"].isin(customers["customer_id"])).sum()),
        ("customer missing from experiment_assignment.csv", (~o["customer_id"].isin(experiment["customer_id"])).sum()),
    ]
    checks = [{"check": c, "found": int(v)} for c, v in checks]

    info = {
        "first order (IST)": str(o["created_at_ist"].min()),
        "last order (IST)": str(o["created_at_ist"].max()),
        "weeks covered": f"{int(o['week'].min())} to {int(o['week'].max())}",
        "delivered orders since launch": f"{int(o['since_launch'].sum()):,}",
        "night orders since launch": f"{int((o['is_night'] & o['since_launch']).sum()):,}",
        "assigned customers with no delivered order": f"{int((~experiment['customer_id'].isin(o['customer_id'])).sum()):,}",
    }
    for c in checks:
        print(f"   check: {c['check']:<80} {c['found']}")
    return checks, info


def write_report(log, near_breakdown, checks, info):
    r = {row["step_id"]: row for row in log.rows}
    q10 = r["exact_duplicates"]["rows_removed"] + r["near_duplicates"]["rows_removed"]
    q11 = r["utc_to_ist"]["rows_affected"]
    first, last = log.rows[0], log.rows[-1]

    lines = [
        "# Data quality log (M1)",
        "",
        "Generated by `src/clean.py`. Every number below comes from that script's output.",
        "",
        f"**Summary:** {first['rows_before']:,} raw rows in `orders.csv` become "
        f"**{last['rows_after']:,} delivered orders**, one row per order, all timestamps in IST, "
        f"refunds netted into their orders.",
        "",
        "## Steps",
        "",
        "| # | Step | Rows before | Rows after | Rows removed | Rows affected | Why |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for row in log.rows:
        why = row["why"].replace("'<order_id>-R'", "`<order_id>-R`")  # as code, or Markdown hides it as an HTML tag
        lines.append(
            f"| {row['step_no']} | {row['step']} | {row['rows_before']:,} | {row['rows_after']:,} | "
            f"{row['rows_removed']:,} | {row['rows_affected']:,} | {why} |"
        )
    lines += [
        "",
        "\"Rows affected\" counts rows changed by a step that removes nothing (city names, time zones) "
        "or, for refunds, the orders that received a refund amount.",
        "",
        "### Near-duplicates: what differed between the two copies",
        "",
    ]
    for k, v in near_breakdown.items():
        lines.append(f"- {k}: {v:,}")
    lines += [
        "",
        "## Answers read from this log",
        "",
        f"- **Q10, duplicate order rows removed: {q10:,}** "
        f"({r['exact_duplicates']['rows_removed']:,} exact + {r['near_duplicates']['rows_removed']:,} near-duplicates).",
        f"- **Q11, raw rows stamped in UTC: {q11:,}** (every `legacy_pos` row; every `app` row is IST).",
        "",
        "## Decisions",
        "",
        "- **Duplicates are removed before test orders.** Q10 counts every duplicate row in the raw file, "
        "including copies of test orders; the test step then removes each test order once.",
        "- **Near-duplicates are found after fixing city and time zone.** Two rows are the same order only if "
        "every value matches once spelling and time zone are standardised, so no real order is merged by mistake.",
        "- **Fully refunded orders stay delivered orders.** They were delivered, then refunded; "
        "the refund is netted in, so their net GMV is 0.",
        "- **Refund rows never count as orders.** Their amount is attached to the original order as `refund_amount`.",
        "",
        "## Checks on the cleaned orders",
        "",
        "Each check counts rows that break a rule; all should be 0.",
        "",
        "| Check | Rows found |",
        "|---|---:|",
    ]
    for c in checks:
        lines.append(f"| {c['check']} | {c['found']:,} |")
    lines += [
        "",
        "The pre-launch night check is the test of the time-zone fix: night delivery did not exist before "
        f"{LAUNCH:%d %b %Y}, so any order between 00:00 and 04:00 IST before then would mean a UTC row was not converted.",
        "",
        "## Coverage",
        "",
    ]
    for k, v in info.items():
        lines.append(f"- {k}: {v}")
    (REPORT / "data_quality.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
