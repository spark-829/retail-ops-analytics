select
    {{ surrogate_key(['trim(po_number)', "cast(" ~ to_int('line_no') ~ " as " ~ dbt.type_string() ~ ")"]) }} as po_line_id,
    trim(po_number) as po_number,
    {{ to_int('line_no') }} as line_no,
    {{ clean_code('item_code') }} as stock_code,
    {{ to_int("coalesce(nullif(ordered_qty, ''), qty_ordered)") }} as qty_ordered,
    {{ to_num('unit_cost_gbp') }} as unit_cost_gbp,
    cast(_data_date as date) as data_date,
    _loaded_at
from {{ latest_rows(source('erp', 'erp_po_lines'), ['trim(po_number)', 'trim(line_no)']) }}
