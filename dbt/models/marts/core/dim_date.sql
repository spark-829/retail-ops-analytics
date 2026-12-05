with days as (
    {{ date_series('2009-12-01', '2011-12-31') }}
)

select
    date_day,
    extract(year from date_day) as year,
    extract(quarter from date_day) as quarter,
    extract(month from date_day) as month,
    {{ dbt.date_trunc('month', 'date_day') }} as month_start,
    {{ fmt_date('date_day', '%Y-%m') }} as year_month,
    {{ fmt_date('date_day', '%b %Y') }} as month_label,
    {{ iso_dow('date_day') }} as iso_day_of_week,
    {{ fmt_date('date_day', '%A') }} as day_name,
    {{ iso_dow('date_day') }} in (6, 7) as is_weekend
from days
