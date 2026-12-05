-- Reconciliation: the fact table's net revenue must equal staging's for the same
-- filters (catches lost or doubled rows in the incremental merge).
with stg as (
    select
        round(sum(line_amount_gbp), 2) as amount,
        count(*) as n
    from {{ ref('stg_online_retail__invoice_lines') }}
    where
        quantity is not null and unit_price_gbp is not null and invoice_date is not null
        and line_category not in ('test', 'bad_debt')
        and not (not is_cancellation and quantity < 0)
        and not (is_cancellation and quantity > 0)
),

fct as (
    select
        round(sum(line_amount_gbp), 2) as amount,
        count(*) as n
    from {{ ref('fct_order_lines') }}
)

select
    stg.amount as stg_amount,
    fct.amount as fct_amount,
    stg.n as stg_rows,
    fct.n as fct_rows
from stg cross join fct
where stg.amount != fct.amount or stg.n != fct.n
