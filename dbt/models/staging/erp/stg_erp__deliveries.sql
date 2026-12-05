select
    trim(shipment_id) as shipment_id,
    trim(carrier) as carrier,
    {{ parse_any_date('delivered_date') }} as delivered_date,
    trim(pod_signed) = 'Y' as is_pod_signed,
    _loaded_at
from {{ source('erp', 'erp_deliveries') }}
{{ keep_latest(['trim(shipment_id)']) }}
