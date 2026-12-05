"""CI check: the freight-billing mart must flag the errors the generator planted.

The generator writes its answer key to data/cache/planted_freight_errors.csv. This
compares it with marts.fct_shipments.is_billing_exception in the DuckDB build.
Usage: python -m tests.check_freight_exceptions
"""
import os
import sys

import duckdb
import pandas as pd

from ingest.config import CACHE_DIR


def main() -> None:
    key = set(pd.read_csv(CACHE_DIR / "planted_freight_errors.csv")["shipment_id"])
    with duckdb.connect(os.environ.get("DUCKDB_PATH", "data/warehouse.duckdb"), read_only=True) as con:
        billed = con.execute("select shipment_id, is_billing_exception from marts.fct_shipments "
                             "where freight_billed_gbp is not null").df()
    key &= set(billed["shipment_id"])
    flagged = set(billed.loc[billed["is_billing_exception"], "shipment_id"])
    recall = len(key & flagged) / max(len(key), 1)
    precision = len(key & flagged) / max(len(flagged), 1)
    print(f"planted={len(key)} flagged={len(flagged)} recall={recall:.3f} precision={precision:.3f}")
    if recall < 0.95 or precision < 0.95:
        sys.exit("freight exception check below 95%")


if __name__ == "__main__":
    main()
