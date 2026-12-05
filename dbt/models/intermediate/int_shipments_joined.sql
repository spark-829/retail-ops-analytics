-- Shipments with their delivery event and carrier bill (either may arrive later).
select
    s.shipment_id,
    s.invoice_no,
    s.customer_id,
    s.ship_to_country,
    s.carrier,
    s.ship_date,
    s.promised_delivery_date,
    d.delivered_date,
    s.weight_kg,
    s.units,
    s.freight_quoted_gbp,
    b.freight_billed_gbp,
    b.bill_ref
from {{ ref('stg_erp__shipments') }} as s
left join {{ ref('stg_erp__deliveries') }} as d on d.shipment_id = s.shipment_id
left join {{ ref('stg_erp__freight_bills') }} as b on b.shipment_id = s.shipment_id
