"""Checks on the CFO memo and the report. They need only the committed files,
except the check on M7, which reads the raw and cleaned orders.

- Every number printed must be found in the results it came from.
- No number may be typed into the scripts that write the text.
- The free delivery bridge must add up, line by line.
"""

import ast
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent.parent
REPORT, RAW = ROOT / "report", ROOT / "data" / "raw"
sys.path.insert(0, str(ROOT / "src"))

import charts
import memo
import report as full_report

NUMBER = r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?(?!\w)"

# Digits that are names or definitions, not results.
NOT_RESULTS = [r"\d\d:\d\d to \d\d:\d\d(?: IST)?", r"\d\d:\d\d(?: IST)?", r"95% (?:CI|interval|confidence|bootstrap)", r"\bM\d\b", r"\bQ\d+\b", r"< 0\.001"]
# In the scripts, also: section and figure numbers, list numbers, file names, colours and number formats...
LABELS = [r"^## \d\. ", r"^\s*(?:\*\*)?\d\. ?", r"\n\d\. ", r"^Figure \d\.", r"\(section \d\)", r"The 12 questions", r"m7\.md",
          r"#[0-9a-f]{6}", r"\{:,?\.\df\}", r"\.(?:json|csv)",
          # definitions: the two fixed dates, hour bands, the UTC offset, "1+ order", significance level, the 50/50 split
          r"^\d{4}-\d\d-\d\d .*:00$", r"^[A-Z][a-z ]+ \d\d-\d\d$", r"orders 04-06", r"5 h 30 min", r"\b1\+ (?:night )?order", r"\(0\.05 divided by",
          r"\ba 50/50 split", r"\(weeks 1 to ", r"discount below 0|all should be 0|net GMV (?:is )?0", r"^datetime64\[\w+\]$|^ISO8601$"]
MARKUP = r"<h2|<section|<pre|<!doctype|base64|\\1|\[\^"  # ...and strings that are HTML or search patterns


def read(name):
    return (REPORT / name).read_text()


def numbers(text):
    return [(t, float(t.replace(",", ""))) for t in re.findall(NUMBER, text)]


def flatten(x):
    if isinstance(x, dict):
        return [v for y in x.values() for v in flatten(y)]
    if isinstance(x, list):
        return [v for y in x for v in flatten(y)]
    return [float(x)] if isinstance(x, (int, float)) and not isinstance(x, bool) else []


def md_table(text, header):
    """The Markdown table whose header row starts with `header`, as text."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"| {header} |"))
    rows = []
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        rows.append([c.strip() for c in line.strip("|").split("|")])
    return pd.DataFrame(rows[2:], columns=rows[0]).set_index(rows[0][0])


def value(cell):
    return float(re.sub(r"[*%,]", "", cell))


@pytest.fixture(scope="module")
def known():
    """Every number in the answer table, the M1 and M2 reports and the experiment results."""
    values = [v for name in ("answers.md", "economics.md", "data_quality.md") for _, v in numbers(read(name))]
    return values + flatten(json.loads(read("experiment_results.json")))


@pytest.fixture(scope="module")
def paused():
    """Totals for the two paused cities, added up from the table in report/economics.md."""
    t = md_table(read("economics.md").split("### Where the night loss comes from")[1], "city").loc[["Gurugram", "Hyderabad"]]
    return {c: sum(value(v) for v in t[c]) for c in t.columns}


def found(token, v, known):
    """True if some result rounds to this number, as it is or as a percentage."""
    d = len(token.split(".")[1]) if "." in token else 0
    half = 0.5 * 10 ** -d + 1e-9
    return any(abs(abs(k * scale) - abs(v)) <= half for k in known for scale in (1, 100))


def unknown_numbers(text, known):
    for pattern in NOT_RESULTS:
        text = re.sub(pattern, " ", text)
    return sorted({t for t, v in numbers(text) if not found(t, v, known)})


# The CFO memo

def test_every_number_in_the_memo_comes_from_the_results(known, paused):
    assert unknown_numbers(read("cfo_memo.md"), known + list(paused.values())) == []


def test_memo_decision_numbers(paused):
    """The numbers the decision rests on, each against its own source."""
    memo, res = read("cfo_memo.md"), json.loads(read("experiment_results.json"))
    margins = dict(re.findall(r"(night|day) (-?[\d.]+)", next(line for line in read("answers.md").splitlines() if line.startswith("| 6 |"))))
    assert f"Margin per order is Rs {margins['night']} at night and Rs {margins['day']} by day" in memo
    assert f"Rs {-res['policy']['pnl_change']:,.0f} worse" in memo
    assert f"rise {res['policy']['break_even_lift_pct']:.1f}% to break even" in memo
    assert f"make {paused['share of the loss']:.0f}% of the loss** (Rs {-paused['night result']:,.0f})" in memo
    assert f"That is Rs {paused['night store cost']:,.0f} over" in memo
    assert f"loses the Rs {paused['margin before store cost']:,.0f} those orders made" in memo

    stores = md_table(read("economics.md"), "store")
    closing = stores[stores["city"].isin(["Gurugram", "Hyderabad"])]["night margin per order"].map(value)
    assert f"All {len(closing)} stores there lose about Rs {-closing.max():.0f} to {-closing.min():.0f} an order" in memo


def test_memo_bridge_adds_up():
    rows = [value(v) for v in md_table(read("cfo_memo.md"), "what changes")["Rs"]]
    assert len(rows) == 7 and sum(rows[:-1]) == rows[-1]
    assert rows[-1] == round(json.loads(read("experiment_results.json"))["policy"]["pnl_change"])


def test_memo_has_three_pieces_of_evidence():
    evidence = read("cfo_memo.md").split("## Evidence")[1].split("## Risks")[0]
    assert re.findall(r"^\*\*(\d)\.", evidence, flags=re.M) == ["1", "2", "3"]


def test_memo_on_disk_is_what_the_results_give():
    assert read("cfo_memo.md") == memo.build(*memo.load_results())


# The report

def outside_code(text):
    return re.sub(r"^```.*?^```", "", text, flags=re.S | re.M)


def sections():
    """{section number: text} of report/report.md."""
    parts = re.split(r"^## (\d+)\. ", outside_code(read("report.md")), flags=re.M)
    return {int(n): text for n, text in zip(parts[1::2], parts[2::2])}


def test_report_on_disk_is_what_the_results_give():
    assert read("report.md") == full_report.build(*memo.load_results())


def test_every_number_in_the_summary_and_captions_comes_from_the_results(known, paused):
    text = sections()[1] + "\n".join(re.findall(r"^\*Figure \d\. (.*)\*$", read("report.md"), flags=re.M))
    assert unknown_numbers(text.replace("(section 7)", ""), known + list(paused.values())) == []


@pytest.mark.parametrize("number, source", [(2, "answers.md"), (3, "data_quality.md"), (4, "economics.md"), (5, "experiment.md"), (7, "cfo_memo.md"), (8, "m7.md")])
def test_each_section_has_the_same_numbers_as_its_source(number, source):
    """Same numbers in the same order, leaving out headings, captions and "Generated by" lines."""
    def body(text):
        return numbers("\n".join(line for line in text.splitlines() if not line.startswith(("#", "*Figure", "!["))))
    assert body(sections()[number].split("\n", 1)[1]) == body(outside_code(read(source)))


def test_experiment_report_matches_its_results_file(paused):
    res = json.loads(read("experiment_results.json"))
    b, cities = res["policy"]["bridge_rupees"], res["fee_on_by_city"]["cities"].values()
    secondary = sum(m["role"] == "secondary" for m in res["effects"].values())
    worked_out = [0.05, 0.05 / 5, 0.05 / secondary, 5, secondary, 2, 1, 9,  # thresholds, counts and list numbers
                  b["basket"] + b["promo"], -b["fee_given_up"] - b["basket"] - b["promo"],
                  sum(res["integrity"]["users_with_no_order"].values()), sum(c["night_pnl"] for c in cities),
                  *(res["policy"]["everyone_free"][k] - res["policy"]["nobody_free"][k] for k in res["policy"]["nobody_free"])]
    text = re.sub(r"\d\d (?:Aug|Sep|Oct|Nov)(?: \d{4})?|50/50|weeks 1 to 8", "", read("experiment.md"))  # dates and names
    assert unknown_numbers(text, flatten(res) + worked_out) == []


def test_all_12_answers_and_queries_are_in_the_report():
    text = read("report.md")
    rows = dict(re.findall(r"^\| (\d+) \| .*? \| ([^|]+) \|$", sections()[2].split("### Answers with")[0], flags=re.M))
    source = dict(re.findall(r"^\| (\d+) \| .*? \| ([^|]+) \|$", read("answers.md").split("## Queries")[0], flags=re.M))
    assert list(rows) == [str(q) for q in range(1, 13)]
    for q in range(1, 13):
        assert numbers(rows[str(q)]) == numbers(source[str(q)]) != []
        assert f"\n#### Q{q}. " in text
        assert (ROOT / "sql" / f"q{q:02d}.sql").read_text().strip() in text


def test_report_bridge_adds_up():
    rows = [value(v) for v in md_table(sections()[5], "cause")["Rs"]]
    assert sum(rows[:-1]) == rows[-1]


def test_every_number_in_m7_matches_its_source(known):
    """M7 is written by hand, so its numbers are checked against the raw file, the cleaned orders and the results."""
    text = read("m7.md")
    b = json.loads(read("experiment_results.json"))["policy"]["bridge_rupees"]
    sums = re.findall(r"(-[\d,]+(?: \+ [\d,]+)+) is (-[\d,]+)", text)
    assert len(sums) == 1
    for parts, total in sums:
        assert sum(value(p) for p in parts.split(" + ")) == value(total)
    assert [value(p) for p in sums[0][0].split(" + ")] == [b["fee_given_up"], b["extra_orders"]]
    assert f"baskets (Rs {b['basket']:,}) and slightly smaller promo discounts (Rs {b['promo']:,})" in text

    raw = pd.read_csv(RAW / "orders.csv", usecols=["order_id", "status", "is_test"])
    refunds, tests = raw[raw["status"] == "REFUNDED"], raw[raw["is_test"]]
    assert f"found {refunds['order_id'].isin(raw.loc[raw['status'] != 'REFUNDED', 'order_id']).sum()} matches out of {len(refunds):,}" in text
    removed = int(next(line for line in read("answers.md").splitlines() if line.startswith("| 10 |")).split("|")[3].replace(",", ""))
    assert f"Q10 is {removed:,} and not {removed - int(tests['order_id'].duplicated().sum()):,}" in text

    orders = pd.read_parquet(ROOT / "data" / "clean" / "order_margin.parquet")
    one = orders[orders["order_id"] == re.search(r"night order (O\d+)", text)[1]].iloc[0]
    share = orders[orders["is_night"] & (orders["store_id"] == one["store_id"]) & (orders["order_date_ist"] == one["order_date_ist"])]
    assert f"with a calculator ({one['contribution']:.2f}) and counted the {len(share)} orders" in text

    counts = r"\bdays? \d(?:, \d and \d)?|28 September|All \d+ tests|3 near-duplicate pairs|2 refund rows|5 h 30 min|\(-66\.43\)|the 29 orders|not 3,685|of 10,128|\bis -531,508"
    assert unknown_numbers(re.sub(counts, "", text), known + [b["basket"] + b["promo"]]) == []


def test_charts_draw_the_results(monkeypatch):
    drawn = {}
    monkeypatch.setattr(charts, "save", lambda fig, name: drawn.update({name: fig.axes[0]}))
    charts.draw(*memo.load_results())
    bands = md_table(read("economics.md"), "hour band")["margin per order"].map(value)
    cities = md_table(read("economics.md").split("## By city")[1], "city")["night margin per order"].map(value)
    weeks = json.loads(read("experiment_results.json"))["novelty"]["weeks"]
    assert np.allclose([p.get_height() for p in drawn["margin_by_hour_band"].patches], bands, atol=0.005)
    assert np.allclose([p.get_width() for p in drawn["night_margin_by_city"].patches][::-1], cities, atol=0.005)
    line = next(line for line in drawn["weekly_lift"].lines if len(line.get_ydata()) == len(weeks) and line.get_marker() == "o")
    assert np.allclose(line.get_ydata(), [w["lift_pct"] for w in weeks])
    for ax in drawn.values():
        assert ax.get_xlabel() and (ax.get_ylabel() or ax.get_yticklabels())


# The PDF

@pytest.fixture(scope="module")
def pdf():
    return PdfReader(REPORT / "report.pdf")


def test_pdf_has_every_number_of_the_report(pdf):
    """Fails when report.md was rebuilt and the PDF was not."""
    printed = {t for page in pdf.pages for t, _ in numbers(page.extract_text())}
    text = re.sub(r"\]\([^)]*\)", "", outside_code(read("report.md")))  # link targets are not printed
    assert {t for t, _ in numbers(text)} - printed == set()


def test_memo_is_one_page_of_the_pdf(pdf):
    pages = [i for i, page in enumerate(pdf.pages) if "CFO memo (M6)" in page.extract_text()][1:]  # the first is the contents list
    assert len(pages) == 1
    text = pdf.pages[pages[0]].extract_text()
    assert "Decision" in text and "What would change my mind" in text and "Habit:" in text


def test_m7_starts_on_its_own_page(pdf):
    title = "8. " + read("m7.md").splitlines()[0].removeprefix("# ")
    starts = [page.extract_text() for page in pdf.pages if title in page.extract_text()][1:]  # the first is the contents list
    assert len(starts) == 1
    assert "What would change my mind" not in starts[0] and starts[0].index(title) < 60  # nothing above it but the footer


def test_pdf_links(pdf):
    links = [a.get_object() for page in pdf.pages for a in page.get("/Annots", [])]
    web = {a["/A"]["/URI"] for a in links if "/URI" in a.get("/A", {})}
    assert web == {full_report.DASHBOARD, full_report.REPO}
    assert len(links) - len([a for a in links if "/URI" in a.get("/A", {})]) == len(sections())  # one per section in the contents


def test_nothing_unfinished_is_published(pdf):
    for text in (read("report.md"), read("cfo_memo.md"), *(page.extract_text() for page in pdf.pages)):
        assert "TO CONFIRM" not in text and "\u2014" not in text


# The scripts that write the text

def text_in(path):
    """Every piece of fixed text in a script, without docstrings and number formats."""
    tree = ast.parse(path.read_text())
    skip = {id(n) for f in ast.walk(tree) if isinstance(f, ast.FormattedValue) and f.format_spec for n in ast.walk(f.format_spec)}
    skip |= {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}  # docstrings
    return [(n.lineno, n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip]


@pytest.mark.parametrize("script", ["clean.py", "answers.py", "economics.py", "experiment.py", "memo.py", "charts.py", "report.py"])
def test_no_number_is_typed_into_the_text(script):
    typed = []
    for line, text in text_in(ROOT / "src" / script):
        if re.search(MARKUP, text):
            continue
        for pattern in NOT_RESULTS + LABELS:
            text = re.sub(pattern, " ", text)
        if re.search(r"\d", text):
            typed.append((line, text))
    assert typed == []
