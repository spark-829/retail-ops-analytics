select
    trim(supplier_id) as supplier_id,
    trim(supplier_name) as supplier_name,
    trim(country) as supplier_country,
    {{ to_int('lead_time_days') }} as promised_lead_time_days,
    trim(payment_terms) as payment_terms,
    {{ parse_any_date('extract_date') }} as extract_date,
    _loaded_at
from {{ source('erp', 'erp_suppliers') }}
{{ keep_latest(['trim(supplier_id)']) }}
