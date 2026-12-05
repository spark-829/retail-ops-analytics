select
    supplier_id,
    supplier_name,
    supplier_country,
    promised_lead_time_days,
    payment_terms
from {{ ref('stg_erp__suppliers') }}
