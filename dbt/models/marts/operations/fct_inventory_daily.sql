{{
    config(
        materialized='incremental',
        unique_key='inventory_snapshot_id',
        incremental_strategy=incremental_strategy(),
        partition_by=({'field': 'snapshot_date', 'data_type': 'date', 'granularity': 'month'}
                      if target.type == 'bigquery' else none),
        cluster_by=(['stock_code'] if target.type == 'bigquery' else none)
    )
}}
-- Daily stock health per stocked item (synthetic stock, real demand).
-- Incremental: new files since the last run, plus a 3-day look-back so demand
-- that arrives with a late file still updates the stock-out flags.
select
    s.inventory_snapshot_id,
    s.snapshot_date,
    s.stock_code,
    s.warehouse,
    s.on_hand_qty,
    s.allocated_qty,
    s.on_hand_qty - s.allocated_qty as available_qty,
    s.on_order_qty,
    s.reorder_point,
    coalesce(d.demand_qty, 0) as demand_qty,
    d.avg_daily_demand_28d,
    case
        when d.avg_daily_demand_28d > 0
            then s.on_hand_qty / d.avg_daily_demand_28d
    end as days_of_cover,
    coalesce(d.demand_qty, 0) > s.on_hand_qty as is_stockout,
    s.on_hand_qty <= s.reorder_point as is_below_reorder_point,
    s._loaded_at
from {{ ref('stg_erp__inventory_snapshots') }} as s
left join {{ ref('int_daily_demand') }} as d
    on d.stock_code = s.stock_code and d.demand_date = s.snapshot_date
{% if is_incremental() %}
    where
        s._loaded_at > (select max(this_run._loaded_at) from {{ this }} as this_run)
        or s.snapshot_date >= (select {{ dbt.dateadd("day", -3, "max(this_run.snapshot_date)") }} from {{ this }} as this_run)
{% endif %}
