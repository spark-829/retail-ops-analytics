"""Download UCI Online Retail II and split it into daily landing files.

Source: Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning Repository.
https://doi.org/10.24432/C5CG6D  (licence CC BY 4.0)

The workbook has two sheets (2009-2010 and 2010-2011). This script:
1. downloads the zip once into data/cache (skipped when it is already there),
2. writes data/cache/online_retail_ii.parquet (used by the synthetic ERP generator),
3. writes one CSV per invoice day to data/landing/online_retail/, values unchanged,
   so the loader can treat the real orders like a daily feed.

Usage: python -m ingest.fetch_online_retail
"""
from __future__ import annotations

import hashlib
import logging
import shutil
import urllib.request
import zipfile

import pandas as pd

from ingest.config import CACHE_DIR, LANDING_DIR

URL = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
ZIP_PATH = CACHE_DIR / "online_retail_ii.zip"
PARQUET_PATH = CACHE_DIR / "online_retail_ii.parquet"
OUT_DIR = LANDING_DIR / "online_retail"

# The workbook and the UCI page use different header names; normalise to these.
COLUMNS = {
    "Invoice": "Invoice", "InvoiceNo": "Invoice",
    "StockCode": "StockCode",
    "Description": "Description",
    "Quantity": "Quantity",
    "InvoiceDate": "InvoiceDate",
    "Price": "Price", "UnitPrice": "Price",
    "Customer ID": "Customer ID", "CustomerID": "Customer ID",
    "Country": "Country",
}

log = logging.getLogger("fetch")


def download() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if ZIP_PATH.exists():
        log.info("zip already cached: %s", ZIP_PATH)
        return
    log.info("downloading %s", URL)
    tmp = ZIP_PATH.with_suffix(".part")
    with urllib.request.urlopen(URL, timeout=300) as resp, open(tmp, "wb") as fh:
        shutil.copyfileobj(resp, fh)
    tmp.rename(ZIP_PATH)


def read_workbook() -> pd.DataFrame:
    if PARQUET_PATH.exists():
        return pd.read_parquet(PARQUET_PATH)
    with zipfile.ZipFile(ZIP_PATH) as zf:
        name = next(n for n in zf.namelist() if n.lower().endswith(".xlsx"))
        log.info("reading %s (takes a few minutes)", name)
        with zf.open(name) as fh:
            sheets = pd.read_excel(fh, sheet_name=None, dtype=str)
    frames = []
    for sheet, df in sheets.items():
        df = df.rename(columns=COLUMNS)[list(dict.fromkeys(COLUMNS.values()))]
        df["source_sheet"] = sheet
        frames.append(df)
        log.info("sheet %-20s rows=%d", sheet, len(df))
    df = pd.concat(frames, ignore_index=True)
    df.to_parquet(PARQUET_PATH, index=False)
    return df


def write_daily_files(df: pd.DataFrame) -> int:
    day = pd.to_datetime(df["InvoiceDate"]).dt.date
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    n = 0
    for d, part in df.groupby(day, sort=True):
        path = OUT_DIR / f"{d:%Y}" / f"online_retail_{d:%Y-%m-%d}.csv"
        path.parent.mkdir(exist_ok=True)
        part.drop(columns=["source_sheet"]).to_csv(path, index=False)
        n += 1
    return n


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    download()
    sha = hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest()
    log.info("zip sha256=%s", sha)
    df = read_workbook()
    log.info("total rows=%d", len(df))
    files = write_daily_files(df)
    log.info("wrote %d daily files to %s", files, OUT_DIR)


if __name__ == "__main__":
    main()
