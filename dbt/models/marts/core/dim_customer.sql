-- One row per known customer (guest checkouts have no ID and are excluded).
with lines as (
    select * from {{ ref('fct_order_lines') }}
    where customer_id is not null
),

agg as (
    select
        customer_id,
        min(invoice_date) as first_order_date,
        max(case when line_type = 'sale' then invoice_date end) as last_order_date,
        count(distinct case when line_type = 'sale' then invoice_no end) as order_count,
        sum(case when line_type = 'sale' then line_amount_gbp else 0 end) as gross_sales_gbp,
        sum(case when line_type = 'return' then -line_amount_gbp else 0 end) as returns_gbp,
        sum(line_amount_gbp) as net_revenue_gbp
    from lines
    group by customer_id
),

latest_country as (
    select
        customer_id,
        country
    from lines
    where true
    qualify row_number() over (partition by customer_id order by invoiced_at desc, invoice_no desc) = 1
)

select
    a.customer_id,
    c.country,
    a.first_order_date,
    a.last_order_date,
    {{ dbt.date_trunc('month', 'a.first_order_date') }} as cohort_month,
    {{ dbt.datediff('a.last_order_date', "cast('" ~ var('dataset_end_date') ~ "' as date)", 'day') }} as days_since_last_order,
    a.order_count,
    a.gross_sales_gbp,
    a.returns_gbp,
    a.net_revenue_gbp
from agg as a
left join latest_country as c on c.customer_id = a.customer_id
