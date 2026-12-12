-- Late files are expected (the ERP releases some 1 to 3 days after their data date), so a
-- PO line may briefly point to a PO header that has not landed yet; the relationships test
-- on stg_erp__po_lines only warns about that. This test fails when a header is still
-- missing 7 days after its lines' data date: a file that never arrived, not a late one.
with lines as (
    select
        po_number,
        data_date
    from {{ ref('stg_erp__po_lines') }}
),

latest as (
    select max(data_date) as latest_data_date
    from lines
)

select
    lines.po_number,
    lines.data_date
from lines
cross join latest
left join {{ ref('stg_erp__purchase_orders') }} as purchase_orders
    on lines.po_number = purchase_orders.po_number
where
    purchase_orders.po_number is null
    and lines.data_date < cast({{ dbt.dateadd('day', -7, 'latest.latest_data_date') }} as date)
