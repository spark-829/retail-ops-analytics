select
    {{ surrogate_key(['trim(po_number)', "cast(" ~ to_int('line_no') ~ " as " ~ dbt.type_string() ~ ")"]) }} as po_line_id,
    trim(po_number) as po_number,
    {{ to_int('line_no') }} as line_no,
    {{ clean_code('item_code') }} as stock_code,
    {{ parse_any_date('received_date') }} as received_date,
    {{ to_int('qty_received') }} as qty_received,
    _loaded_at
from {{ source('erp', 'erp_po_receipts') }}
{{ keep_latest(['trim(po_number)', 'trim(line_no)', 'trim(received_date)']) }}
