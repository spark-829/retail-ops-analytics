-- One row per real invoice line, typed and classified. Exact duplicate rows in the
-- source (same invoice, item, quantity, price, time and customer) are kept once.
with source as (
    select * from {{ source('online_retail', 'online_retail') }}
),

typed as (
    select
        trim(invoice) as invoice_no,
        {{ clean_code('stockcode') }} as stock_code,
        nullif(trim(description), '') as description,
        {{ to_int('quantity') }} as quantity,
        {{ dbt.safe_cast("nullif(trim(invoicedate), '')", dbt.type_timestamp()) }} as invoiced_at,
        {{ to_num('price') }} as unit_price_gbp,
        {{ clean_customer_id('customer_id') }} as customer_id,
        nullif(trim(country), '') as country,
        _source_file,
        _loaded_at,
        _row_number
    from source
),

classified as (
    select
        *,
        cast(invoiced_at as date) as invoice_date,
        left(invoice_no, 1) = 'C' as is_cancellation,
        case
            when {{ regex_match('stock_code', '^[0-9]{5}[A-Z]{0,3}$') }} then 'product'
            when stock_code in ('POST', 'DOT', 'C2') then 'postage'
            when stock_code in ('M', 'MANUAL') then 'manual'
            when stock_code in ('BANK CHARGES', 'AMAZONFEE') then 'fee'
            when stock_code = 'D' then 'discount'
            when stock_code = 'S' then 'samples'
            when stock_code = 'B' then 'bad_debt'
            when stock_code like 'ADJUST%' then 'adjustment'
            when stock_code like 'TEST%' then 'test'
            when stock_code like 'GIFT%' then 'gift_voucher'
            else 'other'
        end as line_category
    from typed
),

keyed as (
    select
        {{ surrogate_key(['invoice_no', 'stock_code', 'description', 'quantity', 'invoiced_at',
                          'unit_price_gbp', 'customer_id', 'country']) }} as order_line_id,
        *
    from classified
)

select
    order_line_id,
    invoice_no,
    invoice_date,
    invoiced_at,
    stock_code,
    description,
    quantity,
    unit_price_gbp,
    quantity * unit_price_gbp as line_amount_gbp,
    customer_id,
    country,
    is_cancellation,
    line_category,
    _source_file,
    _loaded_at
from keyed
where true
qualify row_number() over (partition by order_line_id order by _loaded_at, _source_file, _row_number) = 1
