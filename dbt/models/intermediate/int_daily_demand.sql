{{ config(materialized='table') }}
-- Dense item x day demand for the 500 stocked items, from the real order lines.
-- avg_daily_demand_28d uses the 28 days BEFORE each day, so it is known at start of day.
with items as (
    select stock_code from {{ ref('stg_erp__items_current') }}
),

days as (
    {{ date_series('2009-12-01', var('dataset_end_date')) }}
),

sold as (
    select
        stock_code,
        invoice_date,
        sum(quantity) as demand_qty
    from {{ ref('stg_online_retail__invoice_lines') }}
    where line_category = 'product' and not is_cancellation and quantity > 0 and unit_price_gbp > 0
    group by stock_code, invoice_date
)

select
    i.stock_code,
    d.date_day as demand_date,
    coalesce(s.demand_qty, 0) as demand_qty,
    avg(coalesce(s.demand_qty, 0)) over (
        partition by i.stock_code order by d.date_day
        rows between 28 preceding and 1 preceding
    ) as avg_daily_demand_28d
from items as i
cross join days as d
left join sold as s
    on s.stock_code = i.stock_code and s.invoice_date = d.date_day
