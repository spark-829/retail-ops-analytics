select
    trim(po_number) as po_number,
    trim(supplier_id) as supplier_id,
    {{ parse_any_date('order_date') }} as order_date,
    {{ parse_any_date("coalesce(nullif(promise_dt, ''), promised_date)") }} as promised_date,
    trim(currency) as currency,
    _loaded_at
from {{ source('erp', 'erp_purchase_orders') }}
{{ keep_latest(['trim(po_number)']) }}
