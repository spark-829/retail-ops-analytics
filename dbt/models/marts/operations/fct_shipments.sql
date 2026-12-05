-- One row per outbound shipment (synthetic): delivery performance and freight
-- billing validation (billed vs quoted, with a tolerance set in dbt_project.yml).
select
    shipment_id,
    invoice_no,
    customer_id,
    ship_to_country,
    case
        when ship_to_country = 'United Kingdom' then 'UK'
        when carrier = 'EuroLink Cargo' or ship_to_country in (
            'Austria', 'Belgium', 'Channel Islands', 'Cyprus', 'Czech Republic', 'Denmark', 'EIRE',
            'Finland', 'France', 'Germany', 'Greece', 'Iceland', 'Italy', 'Lithuania', 'Malta',
            'Netherlands', 'Norway', 'Poland', 'Portugal', 'Spain', 'Sweden', 'Switzerland'
        ) then 'Europe'
        else 'Rest of world'
    end as ship_zone,
    carrier,
    ship_date,
    promised_delivery_date,
    delivered_date,
    delivered_date is not null as is_delivered,
    {{ dbt.datediff('ship_date', 'delivered_date', 'day') }} as transit_days,
    case when delivered_date is not null then delivered_date <= promised_delivery_date end as is_on_time,
    weight_kg,
    units,
    freight_quoted_gbp,
    freight_billed_gbp,
    bill_ref,
    freight_billed_gbp - freight_quoted_gbp as freight_variance_gbp,
    (freight_billed_gbp - freight_quoted_gbp) / nullif(freight_quoted_gbp, 0) as freight_variance_pct,
    coalesce(
        abs(freight_billed_gbp - freight_quoted_gbp) > greatest(
            {{ var('freight_tolerance_gbp') }}, freight_quoted_gbp * {{ var('freight_tolerance_pct') }}
        ),
        false
    ) as is_billing_exception
from {{ ref('int_shipments_joined') }}
