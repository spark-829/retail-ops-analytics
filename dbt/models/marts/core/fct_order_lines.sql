{{
    config(
        materialized='incremental',
        unique_key='order_line_id',
        incremental_strategy=incremental_strategy(),
        on_schema_change='append_new_columns',
        partition_by=month_partition('invoice_date'),
        cluster_by=(['stock_code'] if target.type == 'bigquery' else none)
    )
}}
-- Real invoice lines, net of returns: sales are positive, returns (cancellations)
-- negative. Left out: test codes, bad-debt write-offs, and negative non-cancelled
-- lines (stock write-offs such as "damaged", which are not sales), and cancellation
-- lines with a positive quantity (contradictory; flagged by a warning test in staging).
-- Incremental: only rows from files loaded since the last run are merged, so a
-- late-arriving or re-sent file is picked up on the next run.
select
    order_line_id,
    invoice_no,
    invoice_date,
    invoiced_at,
    customer_id,
    customer_id is null as is_guest,
    country,
    stock_code,
    description,
    line_category,
    case when is_cancellation then 'return' else 'sale' end as line_type,
    quantity,
    unit_price_gbp,
    line_amount_gbp,
    _loaded_at
from {{ ref('stg_online_retail__invoice_lines') }}
where
    quantity is not null
    and unit_price_gbp is not null
    and invoice_date is not null
    and line_category not in ('test', 'bad_debt')
    and not (not is_cancellation and quantity < 0)
    and not (is_cancellation and quantity > 0)
    and {{ new_rows_since_last_run() }}
