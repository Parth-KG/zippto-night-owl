"""Print the schema of every raw file: column, type, nulls, distinct values, examples."""

from pathlib import Path

import pandas as pd

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
FILES = [
    "orders.csv",
    "customers.csv",
    "experiment_assignment.csv",
    "stores.csv",
    "riders.csv",
    "cost_rider_by_hour.csv",
]


def schema(df):
    rows = []
    for col in df.columns:
        s = df[col]
        rows.append({
            "column": col,
            "dtype": str(s.dtype),
            "nulls": int(s.isna().sum()),
            "distinct": int(s.nunique(dropna=True)),
            "examples": ", ".join(map(str, s.dropna().unique()[:3])),
        })
    return pd.DataFrame(rows)


def main():
    pd.set_option("display.width", 200)
    pd.set_option("display.max_colwidth", 60)
    for name in FILES:
        df = pd.read_csv(RAW / name)
        print(f"\n=== {name}: {len(df):,} rows x {df.shape[1]} columns")
        print(schema(df).to_string(index=False))


if __name__ == "__main__":
    main()
