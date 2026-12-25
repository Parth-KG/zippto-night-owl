"""Free delivery vs control: the experiment readout (M4).

The unit is the customer, because customers were randomised, not orders. Every
assigned customer is one row, including those who never ordered.

- Primary metric: night orders per assigned user since launch (Q12 asks for it).
- Margin is compared BEFORE night store cost. The store cost is fixed and shared by
  both groups, so splitting it between them would invent a difference.
- 95% confidence intervals: bootstrap over users, fixed seed.
- p-values: two-sided z-test on user-level data (see `compare`).

Outputs
- data/clean/experiment_users.parquet   one row per assigned customer
- report/experiment_results.json        every number used in the report
- report/experiment.md                  the M4 readout
"""

import numpy as np
import pandas as pd
from scipy import stats

from clean import CLEAN, LAUNCH, REPORT, WEEK1_START
from load import load_cost_sheet, rounded, save_results

SEED = 42
N_BOOT = 10_000
FREE, CONTROL = "free_delivery", "control"

# key: (label, numerator column, denominator column or None for "per assigned user", role)
METRICS = {
    "frequency": ("Night orders per assigned user", "night_orders", None, "primary"),
    "conversion": ("Share of assigned users with 1+ night order", "night_user", None, "secondary"),
    "aov": ("Night AOV (GMV)", "night_gmv", "night_orders", "secondary"),
    "margin_per_order": ("Night margin before store cost, per night order", "night_margin", "night_orders", "secondary"),
    "margin_per_user": ("Night margin before store cost, per assigned user", "night_margin", None, "secondary"),
    "day_orders": ("Day orders per assigned user", "day_orders", None, "side effect"),
    "all_margin_per_user": ("Night + day margin before store cost, per assigned user", "all_margin", None, "side effect"),
}


# ---------- data ----------

def build_users(om, experiment, customers):
    """One row per assigned customer. Customers with no orders keep zeros."""
    u = experiment.merge(customers, on="customer_id", how="left", validate="one_to_one")
    om = om.assign(margin_before_store=om["contribution"] + om["store_cost"])
    pre = om[~om["since_launch"]]
    post = om[om["since_launch"]]
    night = post[post["is_night"]]
    day = post[~post["is_night"]]

    def per_customer(df, column=None):
        g = df.groupby("customer_id")
        s = g.size() if column is None else g[column].sum()
        return u["customer_id"].map(s).fillna(0.0).astype(float)

    u["pre_orders"] = per_customer(pre)
    u["pre_gmv"] = per_customer(pre, "gmv")
    u["pre_active"] = (u["pre_orders"] > 0).astype(float)
    u["night_orders"] = per_customer(night)
    u["night_user"] = (u["night_orders"] > 0).astype(float)
    u["night_gmv"] = per_customer(night, "gmv")
    u["night_discount"] = per_customer(night, "discount")
    u["night_margin"] = per_customer(night, "margin_before_store")
    u["day_orders"] = per_customer(day)
    u["all_margin"] = u["night_margin"] + per_customer(day, "margin_before_store")
    u["night_orders_pre_active"] = u["night_orders"] * u["pre_active"]
    u["any_order"] = ((u["pre_orders"] + u["night_orders"] + u["day_orders"]) > 0).astype(float)
    for week in sorted(night["week"].unique()):
        u[f"night_orders_w{week}"] = per_customer(night[night["week"] == week])
    last = night["week"].max()
    u["night_margin_last_week"] = per_customer(night[night["week"] == last], "margin_before_store")
    return u


# ---------- statistics ----------

def compare(u, num, den=None):
    """Metric = sum(num) / sum(den) in each group, and a two-sided z-test on the difference.

    With no denominator this is a plain mean per user. For a per-order metric, one
    user's orders are not independent, so the variance is taken over users: each
    user's residual (num - ratio x den) says how far that user is from the group's ratio.
    """
    value, var = {}, {}
    for group, g in u.groupby("experiment_group"):
        y = g[num]
        x = g[den] if den else pd.Series(1.0, index=g.index)
        value[group] = y.sum() / x.sum()
        residual = (y - value[group] * x) / x.mean()
        var[group] = residual.var(ddof=1) / len(g)
    diff = value[FREE] - value[CONTROL]
    z = diff / np.sqrt(var[FREE] + var[CONTROL])
    return {"free_delivery": value[FREE], "control": value[CONTROL], "diff": diff,
            "lift_pct": 100 * (value[FREE] / value[CONTROL] - 1), "p_value": 2 * stats.norm.sf(abs(z))}


def bootstrap_sums(u, columns, n_boot=N_BOOT, seed=SEED):
    """Resample users with replacement inside each group; return each resample's column sums."""
    rng = np.random.default_rng(seed)
    out = {}
    for group in (FREE, CONTROL):
        x = u.loc[u["experiment_group"] == group, columns].to_numpy(dtype=float)
        n = len(x)
        sums = np.empty((n_boot, len(columns)))
        for b in range(n_boot):
            times_drawn = np.bincount(rng.integers(0, n, n), minlength=n)
            sums[b] = times_drawn @ x
        out[group] = pd.DataFrame(sums, columns=columns).assign(users=n)
    return out


def ci(values):
    low, high = np.percentile(values, [2.5, 97.5])
    return [low, high]


def ratio_ci(boot, num, den=None):
    f, c = (boot[g][num] / boot[g][den or "users"] for g in (FREE, CONTROL))
    return {"diff_ci": ci(f - c), "lift_ci_pct": ci(100 * (f / c - 1))}


# ---------- the readout ----------

def randomisation(u):
    sizes = u["experiment_group"].value_counts()
    city = pd.crosstab(u["city"], u["experiment_group"])
    return {
        "sizes": {FREE: int(sizes[FREE]), CONTROL: int(sizes[CONTROL])},
        "srm_p": stats.chisquare(sizes).pvalue,
        "pre_orders": compare(u, "pre_orders"),
        "pre_aov": compare(u, "pre_gmv", "pre_orders"),
        "pre_active": compare(u, "pre_active"),
        "city_p": stats.chi2_contingency(city)[1],
        "city_share_pct": (100 * city / city.sum()).to_dict(),
    }


def effects(u, boot):
    return {key: {"label": label, "role": role, **compare(u, num, den), **ratio_ci(boot, num, den)}
            for key, (label, num, den, role) in METRICS.items()}


def novelty(u, boot, weeks):
    """Lift in each week, and the slope of lift over the weeks (points of lift per week)."""
    rows, lifts = [], []
    for week in weeks:
        col = f"night_orders_w{week}"
        c = compare(u, col)
        f_b, c_b = (boot[g][col] / boot[g]["users"] for g in (FREE, CONTROL))
        lifts.append(100 * (f_b / c_b - 1))
        rows.append({"week": int(week), "starts": f"{WEEK1_START + pd.Timedelta(weeks=int(week) - 1):%d %b}",
                     "free_delivery": c["free_delivery"], "control": c["control"],
                     "lift_pct": c["lift_pct"], "lift_ci_pct": ci(lifts[-1])})
    slope = np.polyfit(weeks, [r["lift_pct"] for r in rows], 1)[0]
    slope_boot = np.polyfit(weeks, np.vstack(lifts), 1)[0]

    def half(cols):
        point = {g: u.loc[u["experiment_group"] == g, cols].to_numpy().sum() / (u["experiment_group"] == g).sum()
                 for g in (FREE, CONTROL)}
        b = {g: boot[g][cols].sum(axis=1) / boot[g]["users"] for g in (FREE, CONTROL)}
        return {"lift_pct": 100 * (point[FREE] / point[CONTROL] - 1), "lift_ci_pct": ci(100 * (b[FREE] / b[CONTROL] - 1))}

    cols, mid = [f"night_orders_w{w}" for w in weeks], len(weeks) // 2
    return {"weeks": rows, "slope": slope, "slope_ci": ci(slope_boot),
            "first_half": half(cols[:mid]), "second_half": half(cols[mid:])}


def adjusted_lift(u, boot):
    """Lift after giving both groups the same mix of users who had / had not ordered before launch."""
    share = u["pre_active"].mean()

    def rate(active_orders, orders, active, users):
        return share * active_orders / active + (1 - share) * (orders - active_orders) / (users - active)

    cols = ["night_orders_pre_active", "night_orders", "pre_active"]
    point, reps = {}, {}
    for g in (FREE, CONTROL):
        s = u.loc[u["experiment_group"] == g, cols].sum()
        point[g] = rate(*s, (u["experiment_group"] == g).sum())
        reps[g] = rate(*(boot[g][c] for c in cols), boot[g]["users"])
    return {"lift_pct": 100 * (point[FREE] / point[CONTROL] - 1),
            "lift_ci_pct": ci(100 * (reps[FREE] / reps[CONTROL] - 1))}


def whole_rupees(parts, total):
    """Round the parts to whole rupees so that they still add up to the rounded total.

    Rounding each part on its own can leave the sum a rupee or two off. Here every
    part is rounded down, then the missing rupees go to the largest fractions.
    """
    out = {k: int(np.floor(v)) for k, v in parts.items()}
    missing = round(total) - sum(out.values())
    for k in sorted(parts, key=lambda k: parts[k] - out[k], reverse=True)[:missing]:
        out[k] += 1
    return out


def policy(u, boot, eff, night, store_cost, n_weeks, margin_rate):
    """Night P&L since launch if every assigned user had free delivery, against if nobody did.

    Each group's average per user is applied to all assigned users. The store cost is
    the same in both cases: the stores are open either way.

    The bridge explains the change. On the orders that would have come anyway, it takes
    the difference between the groups in each cost line, per order. The extra orders
    then count at the full margin of a free-delivery order.
    """
    n = len(u)
    orders, per_order, per_user = eff["frequency"], eff["margin_per_order"], eff["margin_per_user"]
    fee = night.loc[night["experiment_group"] == CONTROL, "delivery_fee"].mean()

    def scenario(group):
        night_orders = n * orders[group]
        margin = n * per_user[group]
        return {"night_orders": night_orders, "margin_before_store": margin, "store_cost": store_cost,
                "night_pnl": margin - store_cost, "store_cost_per_order": store_cost / night_orders,
                "pnl_per_order": (margin - store_cost) / night_orders}

    nobody, everyone = scenario(CONTROL), scenario(FREE)
    base, extra = nobody["night_orders"], everyone["night_orders"] - nobody["night_orders"]
    last_week_diff = compare(u, "night_margin_last_week")["diff"]
    change = everyone["night_pnl"] - nobody["night_pnl"]

    lines = night.groupby("experiment_group")[["gmv", "discount", "delivery_fee", "rider_cost", "packaging_cost"]].mean()
    gap = lines.loc[FREE] - lines.loc[CONTROL]  # per order, free delivery minus control
    bridge = {
        "fee_given_up": base * gap["delivery_fee"],
        "extra_orders": extra * per_order[FREE],
        "basket": base * margin_rate * gap["gmv"],
        "promo": -base * margin_rate * gap["discount"],
        "rider_and_packaging": -base * (gap["rider_cost"] + gap["packaging_cost"]),
        "store_cost_saving": nobody["store_cost"] - everyone["store_cost"],
    }
    assert np.isclose(sum(bridge.values()), change), "the bridge does not add up to the change"

    # Basket and promo together, in every bootstrap resample: is it more than noise?
    b_orders = {g: boot[g]["night_orders"] for g in (FREE, CONTROL)}
    b_mix = (boot[FREE]["night_margin"] / b_orders[FREE] - boot[CONTROL]["night_margin"] / b_orders[CONTROL] + fee)
    mix = bridge["basket"] + bridge["promo"]
    extra_needed = -(change - bridge["extra_orders"]) / per_order[FREE]
    return {
        "users": n, "fee": fee, "nobody_free": nobody, "everyone_free": everyone,
        "pnl_change": change,
        "pnl_change_ci": ci(n * (boot[FREE]["night_margin"] / boot[FREE]["users"]
                                 - boot[CONTROL]["night_margin"] / boot[CONTROL]["users"])),
        "extra_orders": extra,
        "bridge": bridge,
        "bridge_rupees": whole_rupees(bridge, change),
        "basket_and_promo": mix,
        "basket_and_promo_ci": ci(n * b_orders[CONTROL] / boot[CONTROL]["users"] * b_mix),
        "break_even_extra_orders": extra_needed,
        "break_even_lift_pct": 100 * extra_needed / base,
        "break_even_lift_same_basket_pct": 100 * (per_order[CONTROL] / (per_order[CONTROL] - fee) - 1),
        "weekly_change_whole_period": change / n_weeks,
        "weekly_change_last_week_rate": n * last_week_diff,
    }


def fee_on_by_city(u, store_nights):
    """The night result in each city if every user paid the fee (the control group's terms).

    Same method as `policy`, one city at a time: the control users' average, applied to
    all assigned users of that city, minus the cost of that city's store-nights. A city
    whose whole interval is below zero loses money even with the fee on.
    """
    cost = store_nights.groupby("city")["store_cost"].agg(["sum", "size"])
    cities, reps = {}, {}
    for i, (city, g) in enumerate(u.groupby("city")):
        control = g[g["experiment_group"] == CONTROL]
        orders, margin = (len(g) * control[c].mean() for c in ("night_orders", "night_margin"))
        boot = bootstrap_sums(g, ["night_margin"], seed=SEED + i)[CONTROL]  # own seed: the cities are added up below
        reps[city] = len(g) * boot["night_margin"] / boot["users"] - cost.loc[city, "sum"]
        cities[city] = {"users": len(g), "night_orders": orders,
                        "orders_per_store_night": orders / cost.loc[city, "size"],
                        "margin_before_store": margin, "store_cost": cost.loc[city, "sum"],
                        "night_pnl": margin - cost.loc[city, "sum"], "night_pnl_ci": ci(reps[city]),
                        "pnl_per_order": (margin - cost.loc[city, "sum"]) / orders}
    out = {"cities": cities}
    loses = [c for c in cities if cities[c]["night_pnl_ci"][1] < 0]
    for name, group in (("losing", loses), ("rest", [c for c in cities if c not in loses])):
        out[name] = {"cities": group, "night_pnl": sum(cities[c]["night_pnl"] for c in group),
                     "night_pnl_ci": ci(sum(reps[c] for c in group)) if group else None}
    paid = u[u["experiment_group"] == CONTROL]
    out["margin_per_order"] = paid["night_margin"].sum() / paid["night_orders"].sum()
    out["break_even_orders"] = store_nights["store_cost"].mean() / out["margin_per_order"]
    return out


def integrity(u, om):
    """Things that would break the experiment itself."""
    night = om[om["is_night"] & om["since_launch"]]
    is_control = night["experiment_group"] == CONTROL
    ordered = u[u["any_order"] == 1]
    refund_rate = night.groupby("experiment_group")[["refund_amount", "gmv"]].sum()
    return {
        "customers_in_both_groups": int(u["customer_id"].duplicated().sum()),
        "control_night_orders_with_free_delivery": int((is_control & (night["delivery_fee"] == 0)).sum()),
        "free_night_orders_with_a_fee": int((~is_control & (night["delivery_fee"] > 0)).sum()),
        "assigned_after_launch": int((u["assigned_at"] > LAUNCH).sum()),
        "signed_up_after_launch": int((u["signup_date"] >= LAUNCH).sum()),
        "last_signup": f"{u['signup_date'].max():%d %b %Y}",
        "users_with_no_order": {g: int(((u["experiment_group"] == g) & (u["any_order"] == 0)).sum()) for g in (FREE, CONTROL)},
        "lift_without_zero_order_users_pct": compare(ordered, "night_orders")["lift_pct"],
        "night_refund_rate_pct": (100 * refund_rate["refund_amount"] / refund_rate["gmv"]).to_dict(),
    }


def main():
    om = pd.read_parquet(CLEAN / "order_margin.parquet")
    store_nights = pd.read_parquet(CLEAN / "store_nights.parquet")
    users = build_users(om, pd.read_parquet(CLEAN / "experiment_assignment.parquet"),
                        pd.read_parquet(CLEAN / "customers.parquet"))
    night = om[om["is_night"] & om["since_launch"]]
    assert users["night_orders"].sum() == len(night), "a night order has no assigned user"
    weeks = sorted(night["week"].unique())

    columns = [c for c in users.columns if users[c].dtype == float]
    boot = bootstrap_sums(users, columns)
    eff = effects(users, boot)
    res = {
        "seed": SEED, "n_boot": N_BOOT,
        "randomisation": randomisation(users),
        "effects": eff,
        "novelty": novelty(users, boot, weeks),
        "adjusted_lift": adjusted_lift(users, boot),
        "policy": policy(users, boot, eff, night, float(store_nights["store_cost"].sum()), len(weeks),
                         load_cost_sheet()["gross_margin_on_goods"]),
        "fee_on_by_city": fee_on_by_city(users, store_nights),
        "integrity": integrity(users, om),
        "actual_night_pnl": float(night["contribution"].sum()),
    }
    res = rounded(res)
    users.to_parquet(CLEAN / "experiment_users.parquet", index=False)
    save_results(REPORT / "experiment_results.json", res)
    write_report(res)

    f = res["effects"]["frequency"]
    print(f"Night orders per user: free {f['free_delivery']:.4f}, control {f['control']:.4f}, "
          f"lift {f['lift_pct']:.2f}% (95% CI {f['lift_ci_pct'][0]:.2f} to {f['lift_ci_pct'][1]:.2f}), {p_eq(f['p_value'])}")
    print("Weekly lift %:", [round(w["lift_pct"], 1) for w in res["novelty"]["weeks"]])
    print(f"Everyone free vs nobody free, night P&L change: {res['policy']['pnl_change']:,.0f}")


# ---------- the report ----------

def p_text(p):
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def p_eq(p):
    return "p < 0.001" if p < 0.001 else f"p = {p:.3f}"


def num(v, d=2):
    return f"{round(v, d) + 0.0:,.{d}f}"  # + 0.0 turns -0.0 into 0.0


def span(pair, d=2, unit=""):
    return f"{num(pair[0], d)}{unit} to {num(pair[1], d)}{unit}"


def table(headers, rows, left=1):
    align = ["---"] * left + ["---:"] * (len(headers) - left)
    return ["| " + " | ".join(r) + " |" for r in (headers, align, *rows)]


def write_report(res):
    r, e, nov, pol, chk = (res[k] for k in ("randomisation", "effects", "novelty", "policy", "integrity"))
    freq, conv, day = e["frequency"], e["conversion"], e["day_orders"]
    first, last = nov["weeks"][0], nov["weeks"][-1]
    nobody, everyone = pol["nobody_free"], pol["everyone_free"]
    adj, fee_on = res["adjusted_lift"], res["fee_on_by_city"]
    half_weeks = len(nov["weeks"]) // 2

    # Verdicts, decided by the numbers.
    fades = nov["slope_ci"][1] < 0
    gone = last["lift_ci_pct"][0] <= 0 <= last["lift_ci_pct"][1]
    pays = pol["pnl_change"] > 0
    checks = [("Orders per user before launch", r["pre_orders"], "{:.3f}", 1),
              ("AOV before launch", r["pre_aov"], "{:,.2f}", 1),
              ("Users with 1+ order before launch", r["pre_active"], "{:.2f}%", 100)]
    limit = 0.05 / (len(checks) + 2)
    flag = lambda p: "**flagged**" if p < limit else "ok"
    secondary = [m for m in e.values() if m["role"] == "secondary"]
    strict = 0.05 / len(secondary)

    bridge = pol["bridge_rupees"]
    mix = bridge["basket"] + bridge["promo"]
    mix_is_noise = pol["basket_and_promo_ci"][0] <= 0 <= pol["basket_and_promo_ci"][1]
    cfo = (f"**{'Yes' if pays else 'No'}: giving everyone free night delivery would have made the night P&L since launch "
           f"Rs {abs(pol['pnl_change']):,.0f} {'better' if pays else 'worse'}** (Rs {everyone['night_pnl']:,.0f} against "
           f"Rs {nobody['night_pnl']:,.0f} with no free delivery), because the waived "
           f"Rs {pol['fee']:.0f} fee costs Rs {-bridge['fee_given_up']:,}, while the extra orders bring in only Rs {bridge['extra_orders']:,} and "
           f"basket and promo differences between the groups {'add' if mix >= 0 else 'take away'} Rs {abs(mix):,}.")

    lines = [
        "# Experiment readout: free night delivery vs control (M4)",
        "",
        "Generated by `src/experiment.py`. Every number comes from that script. Delivered orders only; the unit is the "
        "assigned customer, including those who never ordered. Intervals are 95% bootstrap intervals over users "
        f"({res['n_boot']:,} resamples, seed {res['seed']}).",
        "",
        "## Summary",
        "",
        f"- **Q12, the primary metric:** {freq['free_delivery']:.4f} night orders per assigned user with free delivery, "
        f"{freq['control']:.4f} in control. **Lift {freq['lift_pct']:.2f}%** (95% CI {span(freq['lift_ci_pct'], 2, '%')}, "
        f"{p_eq(freq['p_value'])}).",
        f"- **{'The lift fades' if fades else 'The lift does not clearly fade'}:** {first['lift_pct']:.1f}% in launch week, "
        f"{num(last['lift_pct'], 1)}% in the last week (95% CI {span(last['lift_ci_pct'], 1, '%')}).",
        f"- **Does it pay?** {cfo}",
        "",
        "## 1. Were the groups alike before the experiment?",
        "",
        f"Group sizes: {r['sizes'][FREE]:,} free delivery, {r['sizes'][CONTROL]:,} control. Sample-ratio-mismatch test against "
        f"a 50/50 split: {p_eq(r['srm_p'])}, {'no sign of a broken split' if r['srm_p'] >= limit else 'the split looks broken'}.",
        "",
        *table([f"before launch (weeks 1 to {first['week'] - 1})", "free delivery", "control", "p-value", "check"],
               [[name, fmt.format(k * m["free_delivery"]), fmt.format(k * m["control"]), p_text(m["p_value"]), flag(m["p_value"])]
                for name, m, fmt, k in checks]
               + [[f"City mix: {c}", f"{r['city_share_pct'][FREE][c]:.2f}%", f"{r['city_share_pct'][CONTROL][c]:.2f}%", "", ""]
                  for c in sorted(r["city_share_pct"][FREE])]
               + [["City mix, all cities together", "", "", p_text(r["city_p"]), flag(r["city_p"])]]),
        "",
        f"With {len(checks) + 2} checks, a check is flagged only if its p-value is below {limit:.2f} (0.05 divided by {len(checks) + 2}). "
        f"The orders-per-user row is also a dry run of the primary metric on a period with no treatment: "
        f"it shows a {r['pre_orders']['lift_pct']:.2f}% difference, as it should.",
        "",
        "## 2. Effects since launch",
        "",
        *table(["metric", "role", "free delivery", "control", "difference (95% CI)", "lift", "p-value"],
               [effect_row(k, m) for k, m in e.items()], left=2),
        "",
        f"The primary metric is night orders per assigned user, because Q12 asks for it. The other {len(secondary)} are "
        f"secondary, so they should clear a stricter bar of p < {strict:.4f} (0.05 divided by {len(secondary)}).",
        "",
        f"The extra orders come from people ordering more often, not from more people ordering: conversion moved from "
        f"{100 * conv['control']:.2f}% to {100 * conv['free_delivery']:.2f}% ({p_eq(conv['p_value'])}"
        f"{', not a reliable difference' if conv['p_value'] >= strict else ''}).",
        "",
        "Margin is before night store cost. That cost is fixed and shared by both groups, so it is not split between them.",
        "",
        "## 3. Does the lift last? (novelty)",
        "",
        *table(["week", "starts", "free delivery", "control", "lift", "95% CI"],
               [[str(w["week"]), w["starts"], f"{w['free_delivery']:.4f}", f"{w['control']:.4f}", f"{num(w['lift_pct'], 1)}%",
                 span(w["lift_ci_pct"], 1, "%")] for w in nov["weeks"]], left=2),
        "",
        f"**{'Yes, it fades' if fades else 'No clear fade'}.** The lift changes by {nov['slope']:.1f} points a week "
        f"(95% CI {span(nov['slope_ci'], 1)}). It averages {nov['first_half']['lift_pct']:.1f}% over the first {half_weeks} weeks "
        f"(95% CI {span(nov['first_half']['lift_ci_pct'], 1, '%')}) and {nov['second_half']['lift_pct']:.1f}% over the last {len(nov['weeks']) - half_weeks} "
        f"(95% CI {span(nov['second_half']['lift_ci_pct'], 1, '%')}). "
        + ("In the last week the interval includes zero, so there is no measurable lift left. " if gone else "")
        + f"The free-delivery group went from {first['free_delivery']:.4f} to {last['free_delivery']:.4f} orders per user, "
        f"while control went from {first['control']:.4f} to {last['control']:.4f}.",
        "",
        "## 4. Policy view: everyone free, or no one?",
        "",
        cfo,
        "",
        f"Each group's average per user is applied to all {pol['users']:,} assigned users, over the weeks since launch.",
        "",
        *table(["night P&L since launch, Rs", "no one free", "everyone free", "change"],
               [policy_row("Night orders", "night_orders", pol, 0),
                policy_row("Margin before store cost", "margin_before_store", pol, 0),
                policy_row("Night store cost (fixed)", "store_cost", pol, 0),
                policy_row("**Night P&L**", "night_pnl", pol, 0),
                policy_row("Store cost per night order", "store_cost_per_order", pol, 2),
                policy_row("P&L per night order", "pnl_per_order", pol, 2)]),
        "",
        "Where the change comes from:",
        "",
        *table(["cause", "Rs"], bridge_rows(res)),
        "",
        "The lines are rounded to whole rupees together, so they add up to the total exactly.",
        "",
        f"The basket and promo lines come from the {nobody['night_orders']:,.0f} orders that would have come anyway: free-delivery orders "
        f"had a slightly different basket and discount. Together they are Rs {mix:,} (95% CI Rs {span(pol['basket_and_promo_ci'], 0)}), "
        + ("which cannot be told apart from zero." if mix_is_noise else "which is more than chance.")
        + " They are listed so the bridge adds up, not as an effect of free delivery." * mix_is_noise,
        "",
        f"95% CI for the total change: Rs {span(pol['pnl_change_ci'], 0)}.",
        "",
        f"**Spreading the store cost does not pay for the fee.** More orders lower the store cost per order from "
        f"Rs {nobody['store_cost_per_order']:.2f} to Rs {everyone['store_cost_per_order']:.2f}, but the total store bill stays "
        f"Rs {everyone['store_cost']:,.0f}, so no rupee is saved. Only the margin on extra orders can pay for the fee.",
        "",
        f"**Break-even:** with the same bridge, the extra orders must cover the fee given up less the basket and promo lines: "
        f"Rs {-bridge['fee_given_up'] - mix:,} at Rs {e['margin_per_order'][FREE]:.2f} an order is {pol['break_even_extra_orders']:,.0f} extra orders, "
        f"a lift of **{pol['break_even_lift_pct']:.1f}%**. The measured lift is {freq['lift_pct']:.2f}% ({pol['extra_orders']:,.0f} orders), and the top "
        f"of its interval is {freq['lift_ci_pct'][1]:.2f}%. If both groups had the same basket and promo use, break-even would be "
        f"{pol['break_even_lift_same_basket_pct']:.1f}%, so the answer does not depend on those two lines.",
        "",
        f"At the last week's order rates the loss is larger: Rs {pol['weekly_change_last_week_rate']:,.0f} a week, against an "
        f"average of Rs {pol['weekly_change_whole_period']:,.0f} a week over the whole period.",
        "",
        f"With half the users on free delivery, as actually happened, the night P&L was Rs {res['actual_night_pnl']:,.0f}.",
        "",
        "### If everyone pays the fee, city by city",
        "",
        "The same method, one city at a time: the control users' average applied to all assigned users of the city, "
        "minus the cost of that city's store-nights.",
        "",
        *table(["city, everyone paying the fee", "orders per store-night", "margin before store cost, Rs", "store cost, Rs",
                "night P&L, Rs", "95% CI", "P&L per order"],
               [[city, f"{c['orders_per_store_night']:.1f}", f"{c['margin_before_store']:,.0f}", f"{c['store_cost']:,.0f}",
                 f"{c['night_pnl']:,.0f}", span(c["night_pnl_ci"], 0), f"{c['pnl_per_order']:.2f}"]
                for city, c in sorted(fee_on["cities"].items(), key=lambda kv: kv[1]["night_pnl"])]),
        "",
        f"- **{' and '.join(fee_on['losing']['cities'])} lose money even with the fee on:** Rs {fee_on['losing']['night_pnl']:,.0f} together, "
        f"and each interval is wholly below zero.",
        f"- **{' and '.join(fee_on['rest']['cities'])} together:** Rs {fee_on['rest']['night_pnl']:,.0f} "
        f"(95% CI Rs {span(fee_on['rest']['night_pnl_ci'], 0)}).",
        f"- **Break-even with the fee on:** a night order makes Rs {fee_on['margin_per_order']:.2f} before store cost, so a store-night "
        f"needs about **{fee_on['break_even_orders']:.0f} orders**. That is lower than the figure in the unit economics (M2), "
        f"where about half the night orders paid no fee.",
        f"- The cities add up to Rs {sum(c['night_pnl'] for c in fee_on['cities'].values()):,.0f}, slightly off the Rs {nobody['night_pnl']:,.0f} above, "
        f"because the groups' city mix is not exactly equal.",
        "",
        "## 5. Could this result be wrong?",
        "",
        f"1. **Novelty is the main risk.** The {freq['lift_pct']:.2f}% is an average over a lift that went from "
        f"{first['lift_pct']:.1f}% to {num(last['lift_pct'], 1)}%. It describes these weeks; it is not a forecast.",
        f"2. **{'One balance check is flagged' if r['pre_active']['p_value'] < limit else 'Balance checks pass'}.** "
        f"{100 * r['pre_active']['free_delivery']:.2f}% of free-delivery users had ordered before launch, against "
        f"{100 * r['pre_active']['control']:.2f}% in control ({p_eq(r['pre_active']['p_value'])}). Orders per user and AOV "
        f"before launch match. Giving both groups the same mix of earlier and new customers moves the lift from "
        f"{freq['lift_pct']:.2f}% to {adj['lift_pct']:.2f}% (95% CI {span(adj['lift_ci_pct'], 2, '%')}), so it does not drive the result.",
        f"3. **Contamination: none found in the data.** {chk['customers_in_both_groups']} customers are in both groups, "
        f"{chk['control_night_orders_with_free_delivery']} control night orders had free delivery and "
        f"{chk['free_night_orders_with_a_fee']} free-delivery night orders paid a fee. The data cannot show two people sharing one "
        f"account, or extra orders slowing the riders both groups share.",
        f"4. **Users assigned after launch: {chk['assigned_after_launch']}.** {chk['signed_up_after_launch']} signed up after launch; "
        f"the last sign-up was {chk['last_signup']}. So the result is about existing customers, not new ones.",
        f"5. **Users with no orders are kept.** {sum(chk['users_with_no_order'].values()):,} assigned users never had a delivered order "
        f"({chk['users_with_no_order'][FREE]:,} free delivery, {chk['users_with_no_order'][CONTROL]:,} control). Dropping them would "
        f"choose users by what they did after assignment; doing it anyway gives a lift of {chk['lift_without_zero_order_users_pct']:.2f}%.",
        f"6. **Several metrics were tested.** Only the primary one answers Q12. Of the {len(secondary)} secondary metrics, "
        f"{sum(m['p_value'] < strict for m in secondary)} clear the stricter bar: "
        + (", ".join(m["label"][0].lower() + m["label"][1:] for m in secondary if m["p_value"] < strict) or "none") + ".",
        f"7. **Night orders could have replaced day orders.** Day orders per user differ by {day['lift_pct']:.2f}% "
        f"({p_eq(day['p_value'])}), so there is no sign of that. Counting day orders too, free delivery still changes margin by "
        f"Rs {e['all_margin_per_user']['diff']:.2f} per assigned user (95% CI {span(e['all_margin_per_user']['diff_ci'])}).",
        f"8. **Refunds are outside the margin formula.** The refund rate on night orders is close in both groups "
        f"({chk['night_refund_rate_pct'][FREE]:.2f}% free delivery, {chk['night_refund_rate_pct'][CONTROL]:.2f}% control), so this does not "
        f"favour either.",
        f"9. **{len(nov['weeks'])} weeks is short.** The test cannot show whether a longer habit forms, and the policy view assumes everyone "
        f"would react like the users in the test.",
    ]
    (REPORT / "experiment.md").write_text("\n".join(lines) + "\n")


def bridge_rows(res):
    """Every line between "no one free" and "everyone free", in whole rupees that add up."""
    pol, aov = res["policy"], res["effects"]["aov"]
    b = pol["bridge_rupees"]
    return [
        [f"Rs {pol['fee']:.0f} fee given up on orders that would have come anyway", f"{b['fee_given_up']:,}"],
        [f"Margin on the {pol['extra_orders']:,.0f} extra orders", f"{b['extra_orders']:,}"],
        [f"Basket size (AOV {aov[FREE]:.2f} against {aov[CONTROL]:.2f})", f"{b['basket']:,}"],
        ["Promo discounts (free delivery against control)", f"{b['promo']:,}"],
        ["Rider and packaging cost per order", f"{b['rider_and_packaging']:,}"],
        ["Saving on store cost", f"{b['store_cost_saving']:,}"],
        ["**Total change**", f"**{sum(b.values()):,}**"]]


def effect_row(key, m):
    if key == "conversion":
        k, d, unit = 100, 2, " pts"
        shown = [f"{100 * m[g]:.2f}%" for g in (FREE, CONTROL)]
    else:
        k, d, unit = 1, 4 if key in ("frequency", "day_orders") else 2, ""
        shown = [f"{m[g]:,.{d}f}" for g in (FREE, CONTROL)]
    return [m["label"], m["role"], *shown, f"{k * m['diff']:.{d}f}{unit} ({span([k * v for v in m['diff_ci']], d)})",
            f"{m['lift_pct']:.2f}%", p_text(m["p_value"])]


def policy_row(name, key, pol, d):
    a, b = pol["nobody_free"][key], pol["everyone_free"][key]
    return [name, num(a, d), num(b, d), num(b - a, d)]


if __name__ == "__main__":
    main()
