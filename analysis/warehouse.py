"""Read marts and write results to the same warehouse dbt uses (DuckDB or BigQuery)."""
from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def target() -> str:
    return os.environ.get("DBT_TARGET", "local")


def read_sql(sql: str) -> pd.DataFrame:
    """Run SQL written with {marts} / {ml} schema placeholders."""
    if target() == "prod":
        from google.cloud import bigquery

        project = os.environ["GCP_PROJECT_ID"]
        client = bigquery.Client(project=project, location=os.environ.get("BQ_LOCATION", "US"))
        sql = sql.format(marts=f"`{project}.marts`", ml=f"`{project}.ml`")
        return client.query(sql).to_dataframe()
    import duckdb

    path = os.environ.get("DUCKDB_PATH", str(ROOT / "data" / "warehouse.duckdb"))
    with duckdb.connect(path, read_only=True) as con:
        return con.execute(sql.format(marts="marts", ml="ml")).df()


def write_table(df: pd.DataFrame, schema: str, table: str) -> None:
    """Replace a table with df (a load job on BigQuery, so no DML is needed)."""
    if target() == "prod":
        from google.cloud import bigquery

        project = os.environ["GCP_PROJECT_ID"]
        location = os.environ.get("BQ_LOCATION", "US")
        client = bigquery.Client(project=project, location=location)
        ds = bigquery.Dataset(f"{project}.{schema}")
        ds.location = location
        client.create_dataset(ds, exists_ok=True)
        job = client.load_table_from_dataframe(
            df, f"{project}.{schema}.{table}",
            job_config=bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE"))
        job.result()
        return
    import duckdb

    path = os.environ.get("DUCKDB_PATH", str(ROOT / "data" / "warehouse.duckdb"))
    with duckdb.connect(path) as con:
        con.execute(f"create schema if not exists {schema}").fetchall()
        con.register("df_in", df)
        con.execute(f"create or replace table {schema}.{table} as select * from df_in").fetchall()
