-- Business rule: goods cannot be received before the purchase order was raised.
select
    po_line_id,
    order_date,
    received_date
from {{ ref('fct_purchase_orders') }}
where received_date < order_date
