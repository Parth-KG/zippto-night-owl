"""Write the one-page CFO memo (M6) from the result files.

The words are fixed here; every number is read from the results:
- report/economics_results.json    from src/economics.py
- report/experiment_results.json   from src/experiment.py
- report/answers.md                from src/answers.py

The checks in `check_decision` stop the build if the data stops supporting the decision.
"""

import json
import re

from experiment import CONTROL, FREE, bridge_rows, num, p_eq, span, table
from load import ROOT

REPORT = ROOT / "report"
REVIEW_WEEKS = 4  # when to look again: a choice, not a result


def load_results():
    econ, exp = (json.loads((REPORT / f"{name}_results.json").read_text()) for name in ("economics", "experiment"))
    return econ, exp


def answer(q, field):
    """One value from the summary table in report/answers.md, exactly as printed there."""
    summary = (REPORT / "answers.md").read_text().split("## Queries")[0]
    row = next(line for line in summary.splitlines() if line.startswith(f"| {q} |"))
    return re.search(rf"{field}:? (-?[\d,.]*\d)", row).group(1)


def join(names):
    return " and ".join(names)


def check_decision(econ, exp):
    """The decision holds only while these are true."""
    pol, fee_on = exp["policy"], exp["fee_on_by_city"]
    pause = [s for s in econ["stores"] if s["city"] in fee_on["losing"]["cities"]]
    assert econ["per_order"]["night"]["contribution"] < 0 < econ["per_order"]["day"]["contribution"]
    assert pol["pnl_change_ci"][1] < 0, "free delivery no longer clearly loses money"
    assert exp["effects"]["frequency"]["lift_ci_pct"][1] < pol["break_even_lift_pct"]
    assert pause and all(s["margin_per_order"] < 0 for s in pause), "a store in a paused city makes money"
    assert fee_on["rest"]["night_pnl_ci"][0] > 0, "the cities kept open no longer make money with the fee on"
    return pause


def main():
    econ, exp = load_results()
    pause_stores = check_decision(econ, exp)
    night, day = econ["per_order"]["night"], econ["per_order"]["day"]
    pol, fee_on, nov = exp["policy"], exp["fee_on_by_city"], exp["novelty"]["weeks"]
    freq, conv = exp["effects"]["frequency"], exp["effects"]["conversion"]
    city = {c["city"]: c for c in econ["cities"]}
    pause, keep = fee_on["losing"]["cities"], fee_on["rest"]["cities"]
    first, last = nov[0], nov[-1]

    losses = [-s["margin_per_order"] for s in pause_stores]
    per_night = [s["orders_per_store_night"] for s in pause_stores]
    pause_loss = -sum(city[c]["contribution"] for c in pause)
    pause_share = sum(city[c]["share_of_loss"] for c in pause)
    pause_cost = sum(city[c]["store_cost"] for c in pause)
    pause_before = sum(city[c]["before"] for c in pause)
    line_call = min(keep, key=lambda c: fee_on["cities"][c]["night_pnl"])  # the weaker of the cities kept open
    line = fee_on["cities"][line_call]
    bar = f"{fee_on['break_even_orders']:.0f}"
    fee, weeks = f"Rs {pol['fee']:.0f}", econ["weeks"]
    worse = f"Rs {-pol['pnl_change']:,.0f}"

    lines = [
        "# CFO memo: Zippto Night Owl",
        "",
        f"**From:** Parth Krishan Goswami. **Data:** delivered orders, {econ['first_night']} to {econ['last_night']} ({weeks} weeks since launch). "
        "**Night:** 00:00 to 04:00 IST.",
        "",
        f"**The answer:** night delivery loses Rs {-night['contribution']:.2f} an order, Rs {-econ['night_total']:,.0f} in {weeks} weeks, and free "
        f"delivery makes that worse, so charge everyone the fee, pause the two weakest cities and give the other two {REVIEW_WEEKS} weeks to prove themselves.",
        "",
        "## Decision",
        "",
        f"1. **Do not give everyone free night delivery.** It would have made the night result {worse} worse than charging everyone.",
        f"2. **Pause night delivery in {join(pause)}.** All {len(pause_stores)} stores there lose about Rs {min(losses):.0f} to {max(losses):.0f} an order.",
        f"3. **Keep {join(keep)} open with everyone paying the {fee} fee, and review after {REVIEW_WEEKS} weeks.** "
        f"The bar is about {bar} orders per store-night, the break-even with the fee on.",
        "",
        "## Evidence",
        "",
        f"**1. Night orders lose money and day orders do not.** Margin per order is Rs {night['contribution']:.2f} at night and Rs {day['contribution']:.2f} by day. "
        f"A night order makes Rs {econ['night_margin_before_store']:.2f} before the store cost, but keeping a store open costs Rs {econ['store_cost_per_store_night']:,.0f} "
        f"a night, which is Rs {night['store_cost']:.2f} an order.",
        "",
        f"**2. {join(pause)} make {pause_share:.0f}% of the loss** (Rs {pause_loss:,.0f}). Their stores get {min(per_night):.0f} to {max(per_night):.0f} orders a night. "
        "They would lose money even with everyone paying; the other two together would not.",
        "",
        *table(["city", "margin per night order, actual", "orders per store-night, actual", "orders per store-night, all pay",
                f"{weeks}-week result if all pay, Rs (95% CI)"],
               [[c["city"], f"{c['margin_per_order']:.2f}", f"{c['orders_per_store_night']:.1f}", f"{f['orders_per_store_night']:.1f}",
                 f"{f['night_pnl']:,.0f} ({span(f['night_pnl_ci'], 0)})"]
                for c in econ["cities"] for f in [fee_on["cities"][c["city"]]]]),
        "",
        f"**3. Free delivery does not pay for itself.** Night orders per user rose {freq['lift_pct']:.2f}% (95% CI {span(freq['lift_ci_pct'], 2, '%')}); "
        f"they would have to rise {pol['break_even_lift_pct']:.1f}% to break even. Everyone free, against everyone paying:",
        "",
        *table(["what changes", "Rs"], bridge_rows(exp)),
        "",
        "## Risks",
        "",
        f"- **Growth's claim is only partly answered.** The experiment tested free delivery, not night delivery itself, so it cannot show whether nights build a habit. "
        f"{answer(8, 'night_repeat_rate_pct')}% of night customers did order at night again, but free delivery did not reliably bring in more of them "
        f"({100 * conv[FREE]:.2f}% of users against {100 * conv[CONTROL]:.2f}%, {p_eq(conv['p_value'])}).",
        f"- **The lift fades,** from {first['lift_pct']:.1f}% in the first week to {num(last['lift_pct'], 1)}% in the last. The average flatters free delivery.",
        f"- **A pause saves money only if the store cost really stops.** That is Rs {pause_cost:,.0f} over {weeks} weeks. If it does not, the pause "
        f"loses the Rs {pause_before:,.0f} those orders made before store cost.",
        f"- **{line_call} is a close call.** With everyone paying, its {weeks}-week result is Rs {line['night_pnl']:,.0f} and the interval includes zero, "
        "so it could land on either side of the bar.",
        "- **Paused customers may order less by day too.** This data cannot show it.",
        "",
        "## What would change my mind",
        "",
        f"- **{join(pause)}:** the store cost cannot be stopped, or their stores can reach about {bar} orders a night.",
        f"- **{join(keep)}:** stores below about {bar} orders a night at the review. Then pause those too.",
        f"- **Free delivery:** a longer test where the lift holds above {pol['break_even_lift_pct']:.1f}%.",
        "- **Habit:** a test that keeps night delivery out of some areas and shows customers order more overall where it runs.",
    ]
    (REPORT / "cfo_memo.md").write_text("\n".join(lines) + "\n")
    print(f"Wrote report/cfo_memo.md ({sum(len(line.split()) for line in lines)} words)")


if __name__ == "__main__":
    main()
