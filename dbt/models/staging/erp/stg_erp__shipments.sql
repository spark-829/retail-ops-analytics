select
    trim(shipment_id) as shipment_id,
    trim(invoice_no) as invoice_no,
    {{ clean_customer_id('customer_id') }} as customer_id,
    trim(ship_to_country) as ship_to_country,
    trim(carrier) as carrier,
    {{ parse_any_date('ship_date') }} as ship_date,
    {{ parse_any_date('promised_delivery') }} as promised_delivery_date,
    {{ to_num('weight_kg') }} as weight_kg,
    {{ to_int('units') }} as units,
    {{ to_num('freight_quoted_gbp') }} as freight_quoted_gbp,
    _loaded_at
from {{ source('erp', 'erp_shipments') }}
{{ keep_latest(['trim(shipment_id)']) }}
