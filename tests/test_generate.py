"""The synthetic generator is reproducible and plants the documented flaws."""
import hashlib

import pandas as pd
import pytest

from tests.fixtures.fake_retail import make


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    import importlib

    import ingest.config as config
    import ingest.generate_erp as gen

    base = tmp_path_factory.mktemp("data")
    (base / "cache").mkdir()
    make(4000).to_parquet(base / "cache/online_retail_ii.parquet", index=False)
    config.CACHE_DIR, gen.CACHE_DIR = base / "cache", base / "cache"
    gen.OUT = base / "landing/erp"
    gen.main()
    first = {p.relative_to(gen.OUT).as_posix(): hashlib.md5(p.read_bytes()).hexdigest()
             for p in gen.OUT.rglob("*.csv")}
    gen.main()
    second = {p.relative_to(gen.OUT).as_posix(): hashlib.md5(p.read_bytes()).hexdigest()
              for p in gen.OUT.rglob("*.csv")}
    yield gen.OUT, first, second
    importlib.reload(config)
    importlib.reload(gen)


def test_reproducible(generated):
    _, first, second = generated
    assert first == second and len(first) > 100


def test_erp_upgrade_renames_columns_and_date_format(generated):
    out, _, _ = generated
    before = pd.read_csv(next((out / "inventory_snapshots/2011-02-01").glob("*.csv")), dtype=str)
    after = pd.read_csv(next((out / "inventory_snapshots/2011-03-02").glob("*.csv")), dtype=str)
    assert "qty_on_hand" in before and "on_hand_qty" in after
    assert before["snapshot_date"].iloc[0] == "01/02/2011"
    assert after["snapshot_date"].iloc[0] == "2011-03-02"


def test_some_files_arrive_late(generated):
    out, files, _ = generated
    late = [f for f in files if f.split("/")[1] not in f.split("/")[2]]
    assert late, "expected late-arriving files"
