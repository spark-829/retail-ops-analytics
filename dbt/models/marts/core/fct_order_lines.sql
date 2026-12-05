{{
    config(
        materialized='incremental',
        unique_key='order_line_id',
        incremental_strategy=incremental_strategy(),
        on_schema_change='append_new_columns',
        partition_by=({'field': 'invoice_date', 'data_type': 'date', 'granularity': 'month'}
                      if target.type == 'bigquery' else none),
        cluster_by=(['stock_code'] if target.type == 'bigquery' else none)
    )
}}
-- Real invoice lines, net of returns: sales are positive, returns (cancellations)
-- negative. Left out: test codes, bad-debt write-offs, and negative non-cancelled
-- lines (stock write-offs such as "damaged", which are not sales).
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
    {% if is_incremental() %}
        and _loaded_at > (select max(this_run._loaded_at) from {{ this }} as this_run)
    {% endif %}
