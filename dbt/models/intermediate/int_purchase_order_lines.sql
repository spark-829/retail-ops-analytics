-- Purchase order lines with their header and everything received against them.
with receipts as (
    select
        po_line_id,
        min(received_date) as first_received_date,
        max(received_date) as last_received_date,
        sum(qty_received) as qty_received
    from {{ ref('stg_erp__po_receipts') }}
    group by po_line_id
)

select
    l.po_line_id,
    l.po_number,
    l.line_no,
    h.supplier_id,
    l.stock_code,
    h.order_date,
    h.promised_date,
    r.first_received_date,
    r.last_received_date,
    l.qty_ordered,
    coalesce(r.qty_received, 0) as qty_received,
    l.unit_cost_gbp
from {{ ref('stg_erp__po_lines') }} as l
inner join {{ ref('stg_erp__purchase_orders') }} as h on h.po_number = l.po_number
left join receipts as r on r.po_line_id = l.po_line_id
