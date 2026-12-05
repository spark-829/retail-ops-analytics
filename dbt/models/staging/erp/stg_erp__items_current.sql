-- Latest known version of each item; source for the item snapshot (SCD type 2).
select *
from {{ ref('stg_erp__items') }}
where true
qualify row_number() over (partition by stock_code order by extract_date desc, _loaded_at desc) = 1
