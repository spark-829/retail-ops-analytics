-- Completeness: every stocked item has an inventory row on every snapshot day
-- (a missing or half-loaded daily file would break this).
{{ config(severity='warn') }}
with days as (select distinct snapshot_date from {{ ref('fct_inventory_daily') }}),

items as (select distinct stock_code from {{ ref('fct_inventory_daily') }}),

expected as (
    select
        d.snapshot_date,
        i.stock_code
    from days as d cross join items as i
)

select
    e.snapshot_date,
    e.stock_code
from expected as e
left join {{ ref('fct_inventory_daily') }} as f
    on f.snapshot_date = e.snapshot_date and f.stock_code = e.stock_code
where f.stock_code is null
