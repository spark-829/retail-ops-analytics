-- Every stock code seen on a real invoice. Stocked items (500) also carry their
-- current synthetic ERP attributes from the item snapshot.
with codes as (
    select
        stock_code,
        line_category,
        description,
        invoiced_at,
        row_number() over (
            partition by stock_code
            order by case when description is null then 1 else 0 end, invoiced_at desc
        ) as rn
    from {{ ref('stg_online_retail__invoice_lines') }}
),

current_items as (
    select * from {{ ref('snap_items') }}
    where dbt_valid_to is null
)

select
    c.stock_code,
    c.description,
    c.line_category,
    i.stock_code is not null as is_stocked_item,
    i.supplier_id,
    i.unit_cost_gbp,
    i.list_price_gbp,
    i.pack_size,
    i.weight_kg,
    i.reorder_point,
    i.order_up_to
from codes as c
left join current_items as i on i.stock_code = c.stock_code
where c.rn = 1
