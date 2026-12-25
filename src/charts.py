"""Draw the three charts in the report from the result files. Output: report/charts/*.svg"""

import matplotlib

matplotlib.use("svg")
import matplotlib.pyplot as plt

from load import ROOT

OUT = ROOT / "report" / "charts"
BLUE, ORANGE, INK, GRAY, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e4e4e4"
SIZE = (6.8, 2.9)  # inches, the width of the text on an A4 page

plt.rcParams.update({
    "font.family": ["Helvetica", "Arial", "DejaVu Sans"], "font.size": 9, "text.color": INK,
    "axes.edgecolor": GRAY, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
    "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True, "grid.color": GRID,
    "axes.unicode_minus": False, "svg.hashsalt": "zippto",  # a fixed salt gives the same file on every run
})


def save(fig, name):
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / f"{name}.svg", bbox_inches="tight", metadata={"Date": None})
    plt.close(fig)


def margin_by_hour_band(econ):
    names = [b["band"].rsplit(" ", 1) for b in econ["bands"]]
    values = [b["margin_per_order"] for b in econ["bands"]]
    fig, ax = plt.subplots(figsize=SIZE)
    bars = ax.bar(range(len(values)), values, width=0.55, color=[ORANGE if v < 0 else BLUE for v in values])
    ax.bar_label(bars, fmt="{:.2f}", padding=3)
    ax.axhline(0, color=GRAY, linewidth=0.8)
    ax.set_xticks(range(len(values)), [f"{name}\n{hours}" for name, hours in names])
    ax.spines["bottom"].set_visible(False)
    ax.tick_params(axis="x", length=0)
    ax.margins(y=0.14)
    ax.grid(axis="y")
    ax.set_xlabel("Hour band (IST)")
    ax.set_ylabel("Margin per order (Rs)")
    save(fig, "margin_by_hour_band")


def margin_by_city(econ):
    cities = econ["cities"][::-1]  # the first bar is drawn at the bottom
    values = [c["margin_per_order"] for c in cities]
    fig, ax = plt.subplots(figsize=(SIZE[0], 2.4))
    bars = ax.barh(range(len(values)), values, height=0.55, color=ORANGE)
    ax.bar_label(bars, fmt="{:.2f}", padding=3)
    ax.axvline(0, color=GRAY, linewidth=0.8)
    ax.set_yticks(range(len(values)), [f"{c['city']}\n{c['orders_per_store_night']:.1f} orders per store-night" for c in cities])
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.margins(x=0.14)
    ax.set_xlim(right=0)
    ax.grid(axis="x")
    ax.set_xlabel("Margin per night order, after the store cost (Rs)")
    save(fig, "night_margin_by_city")


def weekly_lift(exp):
    weeks = exp["novelty"]["weeks"]
    x, lift = [w["week"] for w in weeks], [w["lift_pct"] for w in weeks]
    below = [w["lift_pct"] - w["lift_ci_pct"][0] for w in weeks]
    above = [w["lift_ci_pct"][1] - w["lift_pct"] for w in weeks]
    fig, ax = plt.subplots(figsize=SIZE)
    ax.axhline(0, color=GRAY, linewidth=0.8)
    ax.errorbar(x, lift, yerr=[below, above], color=BLUE, linewidth=2, marker="o", markersize=6,
                ecolor=GRAY, elinewidth=1.2, capsize=4)
    for w in (weeks[0], weeks[-1]):
        ax.annotate(f"{round(w['lift_pct'], 1) + 0.0:.1f}%", (w["week"], w["lift_pct"]), xytext=(8, 5), textcoords="offset points")
    ax.set_xticks(x, [f"{w['week']}\n{w['starts']}" for w in weeks])
    ax.grid(axis="y")
    ax.set_xlabel("Week, and its first day")
    ax.set_ylabel("Lift in night orders per user (%)")
    save(fig, "weekly_lift")


def draw(econ, exp):
    margin_by_hour_band(econ)
    margin_by_city(econ)
    weekly_lift(exp)
