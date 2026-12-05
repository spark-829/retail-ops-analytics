-- One row per purchase order line (synthetic): supplier on-time, fill rate, lead time.
select
    po_line_id,
    po_number,
    line_no,
    supplier_id,
    stock_code,
    order_date,
    promised_date,
    first_received_date as received_date,
    qty_ordered,
    qty_received,
    unit_cost_gbp,
    qty_ordered * unit_cost_gbp as ordered_value_gbp,
    first_received_date is not null as is_received,
    case
        when first_received_date is not null
            then qty_received / nullif(qty_ordered, 0)
    end as fill_rate,
    {{ dbt.datediff('order_date', 'first_received_date', 'day') }} as lead_time_days,
    {{ dbt.datediff('promised_date', 'first_received_date', 'day') }} as days_late,
    case
        when first_received_date is not null
            then first_received_date <= promised_date
    end as is_on_time,
    case
        when first_received_date is not null
            then qty_received >= qty_ordered
    end as is_in_full
from {{ ref('int_purchase_order_lines') }}
