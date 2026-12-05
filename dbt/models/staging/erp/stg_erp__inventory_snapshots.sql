-- Daily stock per item. Columns were renamed in the 2011-03-01 ERP upgrade
-- (qty_on_hand -> on_hand_qty, ...), so old and new names are merged here.
select
    {{ surrogate_key([clean_code('item_code'), parse_any_date('snapshot_date'), 'trim(warehouse)']) }} as inventory_snapshot_id,
    {{ parse_any_date('snapshot_date') }} as snapshot_date,
    {{ clean_code('item_code') }} as stock_code,
    trim(warehouse) as warehouse,
    {{ to_int("coalesce(nullif(on_hand_qty, ''), qty_on_hand)") }} as on_hand_qty,
    {{ to_int("coalesce(nullif(allocated_qty, ''), qty_allocated)") }} as allocated_qty,
    {{ to_int("coalesce(nullif(on_order_qty, ''), qty_on_order)") }} as on_order_qty,
    {{ to_int('reorder_point') }} as reorder_point,
    _source_file,
    _loaded_at
from {{ source('erp', 'erp_inventory_snapshots') }}
{{ keep_latest([clean_code('item_code'), parse_any_date('snapshot_date'), 'trim(warehouse)']) }}
