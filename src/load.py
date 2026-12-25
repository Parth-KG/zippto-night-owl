"""Read the raw files with explicit types. No cleaning happens here."""

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"


def load_orders():
    # created_at stays a string here: its format tells us the time zone
    # (ISO with a trailing 'Z' = UTC, plain 'YYYY-MM-DD HH:MM:SS' = IST).
    return pd.read_csv(
        RAW / "orders.csv",
        dtype={
            "order_id": "string",
            "customer_id": "string",
            "store_id": "string",
            "rider_id": "string",
            "city": "string",
            "created_at": "string",
            "source_system": "string",
            "status": "string",
            "promo_code": "string",
            "gmv": "float64",
            "discount": "float64",
            "delivery_fee": "float64",
            "promised_minutes": "int64",
            "delivered_minutes": "float64",
            "is_test": "bool",
        },
    )


def load_customers():
    return pd.read_csv(RAW / "customers.csv", parse_dates=["signup_date"])


def load_experiment():
    return pd.read_csv(RAW / "experiment_assignment.csv", parse_dates=["assigned_at"])


def load_stores():
    return pd.read_csv(RAW / "stores.csv")


def load_riders():
    return pd.read_csv(RAW / "riders.csv")


def load_rider_cost():
    return pd.read_csv(RAW / "cost_rider_by_hour.csv")


def load_cost_sheet():
    with open(RAW / "cost_sheet.json") as f:
        return json.load(f)


def rounded(x):
    """Floats to 8 significant digits, so a rebuild writes exactly the same file."""
    if isinstance(x, dict):
        return {str(k): rounded(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [rounded(v) for v in x]
    if isinstance(x, float):  # numpy floats are floats too
        return float(f"{x:.8g}")
    return x


def save_results(path, results):
    path.write_text(json.dumps(results, indent=1) + "\n")
