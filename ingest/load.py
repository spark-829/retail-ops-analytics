"""Load landing files into the raw layer of the warehouse (BigQuery or DuckDB).

- Picks up every landing file whose release date is on or before the as-of date.
- Idempotent: a file already in raw._load_log with the same SHA-256 is skipped;
  a file that is loaded again first has its old rows deleted, so re-running never
  duplicates rows.
- Raw tables keep every value as text, exactly as exported, plus lineage columns
  (_source_file, _data_date, _release_date, _row_number, _loaded_at). Cleaning happens in dbt.
- New columns in an export (for example after the ERP upgrade) are added to the
  raw table instead of failing the load.
- Logs row counts per file group and per table.

Usage:
  python -m ingest.load --target duckdb                   # data/warehouse.duckdb
  python -m ingest.load --target bigquery --project my-gcp-project
"""
from __future__ import annotations

import argparse
import hashlib
import logging
import os
import re
import sys
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from ingest.config import DATA_DIR, LANDING_DIR, as_of_date

log = logging.getLogger("load")
RAW = "raw"
LOG_TABLE = "_load_log"


@dataclass(frozen=True)
class LandingFile:
    path: Path
    table: str
    release_date: date
    root: Path = LANDING_DIR

    @property
    def data_date(self) -> date:
        """Business date of the file's contents, from its name (..._YYYY-MM-DD[_resend].csv)."""
        return date.fromisoformat(re.search(r"\d{4}-\d{2}-\d{2}", self.path.name).group())

    @property
    def name(self) -> str:
        return self.path.relative_to(self.root).as_posix()


def discover(landing: Path = LANDING_DIR) -> list[LandingFile]:
    files = []
    for p in sorted((landing / "online_retail").glob("*/online_retail_*.csv")):
        files.append(LandingFile(p, "online_retail", date.fromisoformat(p.stem[-10:]), landing))
    for p in sorted((landing / "erp").glob("*/*/*.csv")):
        files.append(LandingFile(p, f"erp_{p.parent.parent.name}", date.fromisoformat(p.parent.name), landing))
    return files


def snake(col: str) -> str:
    return re.sub(r"[^0-9a-zA-Z]+", "_", col).strip("_").lower()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_file(f: LandingFile, loaded_at: datetime) -> pd.DataFrame:
    df = pd.read_csv(f.path, dtype=str, keep_default_na=False)
    df.columns = [snake(c) for c in df.columns]
    df["_source_file"] = f.name
    df["_data_date"] = f.data_date.isoformat()
    df["_release_date"] = f.release_date.isoformat()
    df["_row_number"] = range(1, len(df) + 1)
    df["_loaded_at"] = loaded_at
    return df


class DuckDBTarget:
    def __init__(self, path: Path):
        import duckdb

        self.con = duckdb.connect(str(path))
        self.q(f"create schema if not exists {RAW}")

    def q(self, sql: str, params=None) -> list:
        """Run a statement and always consume its result (DuckDB requires it)."""
        return self.con.execute(sql, params or []).fetchall()

    def loaded(self) -> dict[str, str]:
        self._ensure_log()
        rows = self.q(f"select file_name, file_sha256 from {RAW}.{LOG_TABLE}")
        return dict(rows)

    def _ensure_log(self):
        self.q(
            f"create table if not exists {RAW}.{LOG_TABLE} (file_name varchar, table_name varchar, "
            "release_date date, row_count bigint, file_sha256 varchar, loaded_at timestamp, run_id varchar)")

    def replace_files(self, table: str, df: pd.DataFrame) -> None:
        exists = self.q(
            "select count(*) from information_schema.tables where table_schema=? and table_name=?",
            [RAW, table])[0][0]
        self.con.register("incoming", df)
        if not exists:
            self.q(f"create table {RAW}.{table} as select * from incoming")
        else:
            cols = {r[0] for r in self.q(
                "select column_name from information_schema.columns where table_schema=? and table_name=?",
                [RAW, table])}
            for c in df.columns:
                if c not in cols:
                    log.info("  schema change: adding column %s.%s", table, c)
                    self.q(f'alter table {RAW}.{table} add column "{c}" varchar')
            self.q(f"delete from {RAW}.{table} where _source_file in "
                             "(select distinct _source_file from incoming)")
            self.q(f"insert into {RAW}.{table} by name select * from incoming")
        self.con.unregister("incoming")

    def write_log(self, rows: pd.DataFrame) -> None:
        self.con.register("logrows", rows)
        self.q(f"delete from {RAW}.{LOG_TABLE} where file_name in (select file_name from logrows)")
        self.q(f"insert into {RAW}.{LOG_TABLE} by name select * from logrows")
        self.con.unregister("logrows")

    def count(self, table: str) -> int:
        return self.q(f"select count(*) from {RAW}.{table}")[0][0]


class BigQueryTarget:
    """BigQuery raw layer.

    sandbox=True is for the free BigQuery sandbox, which allows load jobs but no DML
    (DELETE/MERGE): a table with any new file is reloaded in full with WRITE_TRUNCATE.
    """

    def __init__(self, project: str, location: str, sandbox: bool = False):
        from google.cloud import bigquery

        self.sandbox = sandbox
        self.bq = bigquery
        self.client = bigquery.Client(project=project, location=location)
        self.project = project
        ds = bigquery.Dataset(f"{project}.{RAW}")
        ds.location = location
        self.client.create_dataset(ds, exists_ok=True)

    def _id(self, table: str) -> str:
        return f"{self.project}.{RAW}.{table}"

    def _exists(self, table: str):
        from google.api_core.exceptions import NotFound

        try:
            return self.client.get_table(self._id(table))
        except NotFound:
            return None

    def loaded(self) -> dict[str, str]:
        if not self._exists(LOG_TABLE):
            return {}
        rows = self.client.query(f"select file_name, file_sha256 from `{self._id(LOG_TABLE)}`").result()
        return {r.file_name: r.file_sha256 for r in rows}

    def _schema(self, df: pd.DataFrame):
        types = {"_row_number": "INT64", "_loaded_at": "TIMESTAMP", "release_date": "DATE",
                 "row_count": "INT64", "loaded_at": "TIMESTAMP"}
        return [self.bq.SchemaField(c, types.get(c, "STRING")) for c in df.columns]

    def _delete(self, table: str, files: list[str]) -> None:
        key = "file_name" if table == LOG_TABLE else "_source_file"
        job = self.client.query(
            f"delete from `{self._id(table)}` where {key} in unnest(@files)",
            job_config=self.bq.QueryJobConfig(
                query_parameters=[self.bq.ArrayQueryParameter("files", "STRING", files)]))
        job.result()

    def _append(self, table: str, df: pd.DataFrame, exists: bool, truncate: bool = False) -> None:
        cfg = self.bq.LoadJobConfig(schema=self._schema(df),
                                    write_disposition="WRITE_TRUNCATE" if truncate else "WRITE_APPEND")
        if exists and not truncate:
            cfg.schema_update_options = [self.bq.SchemaUpdateOption.ALLOW_FIELD_ADDITION]
        self.client.load_table_from_dataframe(df, self._id(table), job_config=cfg).result()

    def replace_files(self, table: str, df: pd.DataFrame) -> None:
        if self.sandbox:  # df holds every file of the table
            self._append(table, df, False, truncate=True)
            return
        existing = self._exists(table)
        if existing is not None:
            new_cols = set(df.columns) - {f.name for f in existing.schema}
            for c in sorted(new_cols):
                log.info("  schema change: adding column %s.%s", table, c)
            self._delete(table, sorted(df["_source_file"].unique()))
        self._append(table, df, existing is not None)

    def write_log(self, rows: pd.DataFrame) -> None:
        exists = self._exists(LOG_TABLE) is not None
        if self.sandbox:
            if exists:
                old = self.client.query(f"select * from `{self._id(LOG_TABLE)}`").to_dataframe()
                old = old[~old["file_name"].isin(rows["file_name"])]
                rows = pd.concat([old, rows], ignore_index=True) if len(old) else rows
            rows = rows.assign(release_date=pd.to_datetime(rows["release_date"]).dt.date,
                               loaded_at=pd.to_datetime(rows["loaded_at"], utc=True),
                               row_count=rows["row_count"].astype("int64"))
            self._append(LOG_TABLE, rows, False, truncate=True)
            return
        if exists:
            self._delete(LOG_TABLE, rows["file_name"].tolist())
        self._append(LOG_TABLE, rows, exists)

    def count(self, table: str) -> int:
        return self.client.get_table(self._id(table)).num_rows


def run(target, as_of: date, landing: Path = LANDING_DIR) -> dict[str, int]:
    run_id = os.environ.get("GITHUB_RUN_ID") or uuid.uuid4().hex[:12]
    loaded_at = datetime.now(timezone.utc).replace(microsecond=0)
    files = [f for f in discover(landing) if f.release_date <= as_of]
    if not files:
        raise SystemExit(f"no landing files on or before {as_of}; run fetch and generate first")
    done = target.loaded()
    hashes = {f.name: sha256(f.path) for f in files}
    todo = [f for f in files if done.get(f.name) != hashes[f.name]]
    log.info("as_of=%s files_available=%d already_loaded=%d to_load=%d",
             as_of, len(files), len(files) - len(todo), len(todo))

    by_table: dict[str, list[LandingFile]] = {}
    for f in todo:
        by_table.setdefault(f.table, []).append(f)
    if getattr(target, "sandbox", False):  # no DML: reload every file of a changed table
        by_table = {t: [f for f in files if f.table == t] for t in by_table}
        log.info("sandbox mode: full reload of %s", ", ".join(sorted(by_table)) or "nothing")

    loaded_rows: dict[str, int] = {}
    for table, group in sorted(by_table.items()):
        frames = [read_file(f, loaded_at) for f in group]
        df = pd.concat(frames, ignore_index=True)
        target.replace_files(table, df)
        target.write_log(pd.DataFrame({
            "file_name": [f.name for f in group],
            "table_name": table,
            "release_date": [f.release_date for f in group],
            "row_count": [len(x) for x in frames],
            "file_sha256": [hashes[f.name] for f in group],
            "loaded_at": loaded_at,
            "run_id": run_id,
        }))
        loaded_rows[table] = len(df)
        log.info("loaded %-26s files=%-5d rows=%-8d table_total=%d",
                 table, len(group), len(df), target.count(table))
    log.info("done: %d new or changed files, %d rows written", len(todo), sum(loaded_rows.values()))
    return loaded_rows


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--target", choices=["duckdb", "bigquery"], default="duckdb")
    p.add_argument("--project", default=os.environ.get("GCP_PROJECT_ID"))
    p.add_argument("--location", default=os.environ.get("BQ_LOCATION", "US"))
    p.add_argument("--duckdb-path", default=str(DATA_DIR / "warehouse.duckdb"))
    p.add_argument("--as-of", type=date.fromisoformat, default=None)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", stream=sys.stdout)

    as_of = args.as_of or as_of_date()
    if args.target == "bigquery":
        if not args.project:
            p.error("--project or GCP_PROJECT_ID is required for BigQuery")
        sandbox = os.environ.get("BQ_SANDBOX", "false").lower() == "true"
        target = BigQueryTarget(args.project, args.location, sandbox=sandbox)
    else:
        target = DuckDBTarget(Path(args.duckdb_path))
    run(target, as_of)


if __name__ == "__main__":
    main()
