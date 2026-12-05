-- Carrier freight invoice lines. Dates here use the carriers' DD-Mon-YYYY format.
select
    trim(shipment_id) as shipment_id,
    trim(carrier) as carrier,
    trim(bill_ref) as bill_ref,
    {{ parse_any_date('ship_date') }} as ship_date,
    {{ to_num('amount_billed_gbp') }} as freight_billed_gbp,
    _loaded_at
from {{ source('erp', 'erp_freight_bills') }}
{{ keep_latest(['trim(shipment_id)']) }}
