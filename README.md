# Retail Ops Analytics

A personal portfolio project: an analytics-engineering pipeline that takes messy order
and ERP exports, loads them into BigQuery, models and tests them with dbt on a daily
schedule, and feeds a Power BI report and a Python churn model.

[![ci](https://github.com/spark-829/retail-ops-analytics/actions/workflows/ci.yml/badge.svg)](https://github.com/spark-829/retail-ops-analytics/actions/workflows/ci.yml)
[![daily](https://github.com/spark-829/retail-ops-analytics/actions/workflows/daily.yml/badge.svg)](https://github.com/spark-829/retail-ops-analytics/actions/workflows/daily.yml)

- **dbt docs and lineage graph:** https://spark-829.github.io/retail-ops-analytics/
- **Churn notebook:** [analysis/customer_rfm_churn.ipynb](analysis/customer_rfm_churn.ipynb)
- **Power BI report:** see [powerbi/](powerbi/)

## Data: what is real and what is synthetic

| Data | Real or synthetic | Source |
|---|---|---|
| Customer orders, returns, products, customers | **Real** | UCI Online Retail II: about 1.07M invoice lines from a UK online giftware wholesaler, Dec 2009 to Dec 2011 |
| Suppliers, purchase orders, receipts, daily stock, shipments, deliveries, freight bills | **Synthetic** | [`ingest/generate_erp.py`](ingest/generate_erp.py), fixed seed, keyed to the real stock codes, daily demand and invoices |

The synthetic ERP side exists because public datasets rarely include inventory or freight
data. It is clearly labelled in the models, the docs site and the report. Its exports
carry deliberate flaws, so the cleaning has real work to do:

- duplicate rows inside files, and whole files re-sent under a new name;
- late-arriving files, released 1 to 3 days after their data date;
- an "ERP upgrade" on 2011-03-01 that renames columns (`qty_on_hand` to `on_hand_qty`, ...)
  and switches dates from `DD/MM/YYYY` to ISO; carrier freight bills use `DD-Mon-YYYY`;
- stock codes with stray spaces and lower case;
- planted freight billing errors (see [docs/synthetic-data.md](docs/synthetic-data.md)).

The real orders bring their own problems: cancellations (`C` invoices, negative quantities),
about a fifth of lines without a customer ID, service codes such as `POST` and `M`
mixed in with products, stock write-offs entered as negative sales, and exact duplicate rows.

## Architecture

```mermaid
flowchart LR
    A[UCI Online Retail II<br/>real orders] --> F[fetch_online_retail.py<br/>daily landing files]
    G[generate_erp.py<br/>synthetic ERP exports] --> L
    F --> L[load.py<br/>idempotent loader<br/>load log, row counts]
    L --> R[(BigQuery raw)]
    R --> S[dbt staging<br/>stg_*]
    S --> I[dbt intermediate<br/>int_*]
    I --> M[dbt marts<br/>dim_* / fct_*]
    S --> SN[dbt snapshot<br/>snap_items SCD2]
    SN --> M
    M --> P[Power BI report]
    M --> N[pandas + scikit-learn<br/>RFM + churn]
    N --> ML[(ml.customer_scores)]
    ML --> P
```

Everything runs daily in GitHub Actions ([`daily.yml`](.github/workflows/daily.yml)):
fetch, generate, load, `dbt source freshness`, `dbt build` (models, snapshot and tests),
customer scoring, then the dbt docs site is published to GitHub Pages. A failing test
fails the run.

**Replay.** The source history ends in 2011, so the daily run replays it: the first run
loads everything up to 2011-09-30, and each later day releases one more business day of
files. That way every run has new data, late files arrive, and the incremental models
and the snapshot do real work. `ingest/config.py` holds the dates.

## The dbt project

| Layer | Models | Notes |
|---|---|---|
| Staging (views) | `stg_online_retail__invoice_lines`, `stg_erp__*` (10) | types, cleaning, renamed-column merges, three date formats, de-duplication |
| Snapshot | `snap_items` | SCD type 2 history of item cost, price, supplier and reorder point |
| Intermediate | `int_daily_demand`, `int_purchase_order_lines`, `int_shipments_joined` | dense daily demand with a trailing 28-day average |
| Marts (tables) | `dim_date`, `dim_product`, `dim_customer`, `dim_supplier` | |
| | `fct_order_lines` (incremental), `fct_returns` | real sales net of returns |
| | `fct_inventory_daily` (incremental) | days of cover, stock-outs, below-reorder-point flag |
| | `fct_purchase_orders` | supplier on-time, in-full, fill rate, lead time |
| | `fct_shipments` | on-time delivery, freight billed vs quoted, billing exceptions |
| | `fct_customer_cohorts` | monthly cohort retention |

On BigQuery, the incremental models merge on their keys and are partitioned by month and
clustered by stock code. They pick up rows by load time, so a late file is caught on the
next run.

**Tests (112):** `unique` and `not_null` on every primary key, `relationships` on every
foreign key, `accepted_values`, and project-specific generic tests (`not_negative`,
`expression_is_true`, `unique_combination`, `share_below`). Business rules tested:

- goods received never exceed the order by more than 5%;
- stock on hand is never negative, and allocated stock never exceeds it;
- nothing is delivered before it ships, and nothing is received before it is ordered;
- `fct_order_lines` reconciles to staging (row count and revenue), which catches lost or
  doubled rows in the incremental merge;
- every stocked item has a stock row every day (warning).

CI ([`ci.yml`](.github/workflows/ci.yml)) rebuilds the whole project on DuckDB on every push, with no
cloud cost. It also inserts a bad row and checks that `dbt build` fails, and it checks that the
freight mart flags the billing errors the generator planted.

## Tools used

Python 3.12, pandas, google-cloud-bigquery, DuckDB, dbt Core with dbt-bigquery and
dbt-duckdb, Google BigQuery, GitHub Actions (cron, Workload Identity Federation,
GitHub Pages), scikit-learn, Jupyter, matplotlib, sqlfluff, pytest and Power BI.

## Rebuild it yourself

### Option A: on your laptop with DuckDB (no cloud account, about 10 minutes)

```bash
git clone https://github.com/spark-829/retail-ops-analytics && cd retail-ops-analytics
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m ingest.fetch_online_retail        # downloads about 45 MB, splits it into daily files
python -m ingest.generate_erp               # synthetic ERP exports
AS_OF=2011-12-09 python -m ingest.load      # Windows PowerShell: $env:AS_OF="2011-12-09"
cd dbt && dbt build --profiles-dir . && cd ..
python -m analysis.score_customers
```

### Option B: on BigQuery

1. Run [`infra/gcp-setup.sh`](infra/gcp-setup.sh) in Google Cloud Shell (edit `REPO` at the top
   first). It creates a project, links billing if you have an active billing account (plus a
   budget alert), and gives one GitHub repo keyless BigQuery access through Workload Identity
   Federation. No key file is created.
2. Put the three values it prints into the `env:` block of
   [`daily.yml`](.github/workflows/daily.yml), or set repository variables with the same names.
   Turn on GitHub Pages with "GitHub Actions" as the source.
3. Run the `daily` workflow from the Actions tab.

Locally: `gcloud auth application-default login`, set `GCP_PROJECT_ID` and `DBT_TARGET=prod`,
and run the commands from Option A with `--target bigquery` for the loader.

**Sandbox or billing.** With `BQ_SANDBOX=true` the pipeline runs on the free BigQuery sandbox,
which needs no card but allows no DML (`DELETE`, `MERGE`). In that mode the loader reloads
changed tables in full, dbt runs incremental models as full refreshes, the snapshot is
skipped, and tables aren't partitioned. The incremental merges and the SCD2 snapshot still
run in CI on DuckDB on every push. With billing linked, set `BQ_SANDBOX=false` and everything
runs on BigQuery.

**Cost controls.** The data is well under 1 GiB, inside BigQuery's free tier (10 GiB storage
and 1 TiB of queries a month). Every dbt query is capped at 5 GB scanned
(`maximum_bytes_billed`), and with billing linked the setup script adds a budget alert.

## Credits and licence

Online Retail II: Chen, D. (2012). *Online Retail II* [Dataset]. UCI Machine Learning
Repository. https://doi.org/10.24432/C5CG6D. Licensed CC BY 4.0. The landing files keep the
original values; all cleaning happens in dbt.

Code © Vicson Yaris. See [LICENSE](LICENSE).
