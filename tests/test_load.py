"""Loader tests: idempotency, re-sent files, schema changes and the replay date."""
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from ingest import load
from ingest.config import BACKFILL_END, DATASET_END, as_of_date


def _write(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)


@pytest.fixture
def landing(tmp_path):
    root = tmp_path / "landing"
    _write(root / "online_retail/2011/online_retail_2011-10-01.csv",
           [{"Invoice": "1", "StockCode": "85123A", "Customer ID": "13085.0"}] * 2)
    _write(root / "erp/inventory_snapshots/2011-10-01/inventory_snapshots_2011-10-01.csv",
           [{"item_code": "85123A", "qty_on_hand": "5"}])
    return root


def _count(db: Path, table: str) -> int:
    with duckdb.connect(str(db)) as con:
        return con.execute(f"select count(*) from raw.{table}").fetchall()[0][0]


def test_rerun_does_not_duplicate(tmp_path, landing):
    db = tmp_path / "w.duckdb"
    first = load.run(load.DuckDBTarget(db), date(2011, 10, 1), landing)
    second = load.run(load.DuckDBTarget(db), date(2011, 10, 1), landing)
    assert first == {"erp_inventory_snapshots": 1, "online_retail": 2}
    assert second == {}
    assert _count(db, "online_retail") == 2


def test_changed_file_replaces_its_rows(tmp_path, landing):
    db = tmp_path / "w.duckdb"
    load.run(load.DuckDBTarget(db), date(2011, 10, 1), landing)
    _write(landing / "online_retail/2011/online_retail_2011-10-01.csv",
           [{"Invoice": "1", "StockCode": "85123A", "Customer ID": "13085.0"}] * 3)
    load.run(load.DuckDBTarget(db), date(2011, 10, 1), landing)
    assert _count(db, "online_retail") == 3


def test_future_files_wait_for_their_release_date(tmp_path, landing):
    db = tmp_path / "w.duckdb"
    _write(landing / "erp/inventory_snapshots/2011-10-04/inventory_snapshots_2011-10-01_resend.csv",
           [{"item_code": "85123A", "qty_on_hand": "5"}])
    load.run(load.DuckDBTarget(db), date(2011, 10, 1), landing)
    assert _count(db, "erp_inventory_snapshots") == 1
    load.run(load.DuckDBTarget(db), date(2011, 10, 4), landing)
    assert _count(db, "erp_inventory_snapshots") == 2


def test_new_column_is_added(tmp_path, landing):
    db = tmp_path / "w.duckdb"
    load.run(load.DuckDBTarget(db), date(2011, 10, 1), landing)
    _write(landing / "erp/inventory_snapshots/2011-10-02/inventory_snapshots_2011-10-02.csv",
           [{"item_code": "85123A", "on_hand_qty": "7"}])
    load.run(load.DuckDBTarget(db), date(2011, 10, 2), landing)
    with duckdb.connect(str(db)) as con:
        rows = con.execute("select qty_on_hand, on_hand_qty, _data_date from raw.erp_inventory_snapshots "
                           "order by _data_date").fetchall()
    assert rows == [("5", None, "2011-10-01"), (None, "7", "2011-10-02")]


def test_lineage_columns_and_snake_case(tmp_path, landing):
    db = tmp_path / "w.duckdb"
    load.run(load.DuckDBTarget(db), date(2011, 10, 1), landing)
    with duckdb.connect(str(db)) as con:
        cols = [r[0] for r in con.execute("describe raw.online_retail").fetchall()]
    assert cols[:3] == ["invoice", "stockcode", "customer_id"]
    assert {"_source_file", "_data_date", "_release_date", "_row_number", "_loaded_at"} <= set(cols)


def test_as_of_date_replay(monkeypatch):
    monkeypatch.delenv("AS_OF", raising=False)
    from ingest import config
    start = config.REPLAY_START
    assert as_of_date(date(2000, 1, 1)) == BACKFILL_END
    assert as_of_date(start) == date(2011, 10, 1)
    assert as_of_date(date(2030, 1, 1)) == DATASET_END
    monkeypatch.setenv("AS_OF", "2010-05-05")
    assert as_of_date() == date(2010, 5, 5)


class FakeSandbox:
    """Stands in for BigQueryTarget(sandbox=True): records full-table reloads."""
    sandbox = True

    def __init__(self):
        self.log, self.tables = {}, {}

    def loaded(self):
        return dict(self.log)

    def replace_files(self, table, df):
        self.tables[table] = df  # WRITE_TRUNCATE

    def write_log(self, rows):
        self.log.update(zip(rows["file_name"], rows["file_sha256"]))

    def count(self, table):
        return len(self.tables[table])


def test_sandbox_mode_reloads_whole_table(landing):
    t = FakeSandbox()
    load.run(t, date(2011, 10, 1), landing)
    _write(landing / "online_retail/2011/online_retail_2011-10-02.csv",
           [{"Invoice": "2", "StockCode": "22423", "Customer ID": ""}])
    written = load.run(t, date(2011, 10, 2), landing)
    assert written == {"online_retail": 3}            # both days, not just the new file
    assert len(t.tables["online_retail"]) == 3
    assert load.run(t, date(2011, 10, 2), landing) == {}  # nothing new, nothing written
