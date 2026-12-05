-- Returned / cancelled lines, as positive quantities and values.
select
    order_line_id,
    invoice_no,
    invoice_date,
    customer_id,
    country,
    stock_code,
    line_category,
    -quantity as qty_returned,
    -line_amount_gbp as return_value_gbp
from {{ ref('fct_order_lines') }}
where line_type = 'return'
