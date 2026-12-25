"""Checks on the CFO memo and the report. They need only the committed files.

- Every number printed must be found in the results it came from.
- No number may be typed into the scripts that write the text.
- The free delivery bridge must add up, line by line.
"""

import ast
import json
import re
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "report"
NUMBER = r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?(?!\w)"

# Digits that are names or definitions, not results.
NOT_RESULTS = [r"\d\d:\d\d to \d\d:\d\d(?: IST)?", r"\d\d:\d\d(?: IST)?", r"95% (?:CI|interval|confidence)", r"\bM\d\b", r"\bQ\d+\b"]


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


# The scripts that write the text

def text_in(path):
    """Every piece of fixed text in a script, without docstrings and number formats."""
    tree = ast.parse(path.read_text())
    skip = {id(n) for f in ast.walk(tree) if isinstance(f, ast.FormattedValue) and f.format_spec for n in ast.walk(f.format_spec)}
    skip |= {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}  # docstrings
    return [(n.lineno, n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip]


@pytest.mark.parametrize("script", ["memo.py"])
def test_no_number_is_typed_into_the_text(script):
    typed = []
    for line, text in text_in(ROOT / "src" / script):
        for pattern in NOT_RESULTS:
            text = re.sub(pattern, " ", text)
        text = re.sub(r"^\s*(?:\*\*)?\d\. ?(?:\*\*)?|\n\d\. ", " ", text)  # list numbers
        if re.search(r"\d", text):
            typed.append((line, text))
    assert typed == []
