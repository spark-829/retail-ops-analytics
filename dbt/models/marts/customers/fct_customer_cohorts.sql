-- Monthly cohort retention: share of each first-purchase cohort that bought again
-- N months later. Note: the data starts in Dec 2009, so the Dec 2009 cohort also
-- holds every older customer (left-censored).
with orders as (
    select distinct
        customer_id,
        {{ dbt.date_trunc('month', 'invoice_date') }} as order_month
    from {{ ref('fct_order_lines') }}
    where line_type = 'sale' and customer_id is not null
),

cohorts as (
    select
        customer_id,
        min(order_month) as cohort_month
    from orders
    group by customer_id
),

sizes as (
    select
        cohort_month,
        count(*) as cohort_size
    from cohorts
    group by cohort_month
),

activity as (
    select
        c.cohort_month,
        {{ dbt.datediff('c.cohort_month', 'o.order_month', 'month') }} as months_since_first_order,
        count(distinct o.customer_id) as active_customers
    from orders as o
    inner join cohorts as c on c.customer_id = o.customer_id
    group by
        c.cohort_month,
        {{ dbt.datediff('c.cohort_month', 'o.order_month', 'month') }}
)

select
    {{ surrogate_key(['a.cohort_month', 'a.months_since_first_order']) }} as cohort_period_id,
    a.cohort_month,
    a.months_since_first_order,
    s.cohort_size,
    a.active_customers,
    a.active_customers / s.cohort_size as retention_rate
from activity as a
inner join sizes as s on s.cohort_month = a.cohort_month
