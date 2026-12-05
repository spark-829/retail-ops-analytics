-- Every weekly item master extract, typed. One row per item per extract.
select
    {{ clean_code('item_code') }} as stock_code,
    nullif(trim(item_desc), '') as item_description,
    trim(supplier_id) as supplier_id,
    {{ to_num('unit_cost_gbp') }} as unit_cost_gbp,
    {{ to_num('list_price_gbp') }} as list_price_gbp,
    {{ to_int('pack_size') }} as pack_size,
    {{ to_num('weight_kg') }} as weight_kg,
    {{ to_int('reorder_point') }} as reorder_point,
    {{ to_int('order_up_to') }} as order_up_to,
    {{ parse_any_date("last_modified") }} as last_modified_date,
    cast({{ parse_any_date("last_modified") }} as {{ dbt.type_timestamp() }}) as last_modified_at,
    cast(_data_date as date) as extract_date,
    _source_file,
    _loaded_at
from {{ source('erp', 'erp_items') }}
{{ keep_latest([clean_code('item_code'), '_data_date']) }}
