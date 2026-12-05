"""DEV/TEST FIXTURE ONLY: a small fake file shaped like Online Retail II.

Used by unit tests and by offline development when the real dataset can't be
downloaded. No result in the README or the report comes from this file.

Usage: python -m tests.fixtures.fake_retail [rows]
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from ingest.config import CACHE_DIR


def make(rows: int = 60_000, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    skus = [f"{rng.integers(10000, 99999)}{rng.choice(['', '', 'A', 'B'])}" for _ in range(600)]
    skus += ["POST", "M", "DOT", "BANK CHARGES"]
    customers = [f"{c}.0" for c in rng.integers(12346, 18287, 900)]
    countries = ["United Kingdom"] * 8 + ["Germany", "France", "EIRE", "Australia", "Spain"]
    start, days = datetime(2009, 12, 1, 8), 739
    out, inv = [], 489000
    while len(out) < rows:
        inv += 1
        ts = start + timedelta(days=int(rng.integers(0, days)), minutes=int(rng.integers(0, 600)))
        cust = "" if rng.random() < 0.2 else str(rng.choice(customers))
        country = str(rng.choice(countries))
        cancel = rng.random() < 0.02
        for _ in range(int(rng.integers(1, 15))):
            sku = str(rng.choice(skus[:150] if rng.random() < 0.7 else skus))
            qty = int(rng.choice([1, 2, 3, 6, 12, 24, 48]))
            out.append({"Invoice": f"{'C' if cancel else ''}{inv}", "StockCode": sku,
                        "Description": f"ITEM {sku}", "Quantity": str(-qty if cancel else qty),
                        "InvoiceDate": ts.strftime("%Y-%m-%d %H:%M:%S"),
                        "Price": f"{rng.uniform(0.3, 12):.2f}", "Customer ID": cust, "Country": country})
    df = pd.DataFrame(out)
    df = pd.concat([df, df.sample(frac=0.01, random_state=1)]).sort_index(kind="stable")
    df["source_sheet"] = "fixture"
    return df.reset_index(drop=True)


if __name__ == "__main__":
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 60_000
    make(n).to_parquet(CACHE_DIR / "online_retail_ii.parquet", index=False)
    print("wrote fixture parquet (NOT the real dataset)")
