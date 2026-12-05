# The synthetic ERP data

`ingest/generate_erp.py` simulates the back office of the wholesaler in Online Retail II.
It is **synthetic**. Only the stock codes, the daily demand and the invoices it is keyed to
come from the real dataset. The seed is fixed (`SEED` in `ingest/config.py`), so every run
produces the same files.

## What it simulates

| Export | Grain | How it is made |
|---|---|---|
| `suppliers` | 12 invented suppliers, monthly extract | fixed lead times, on-time and fill-rate profiles |
| `items` | 500 stocked items, weekly extract | the 500 stock codes with the most real order lines; cost about 42 to 60% of the median selling price; reorder point = average daily demand x (lead time + 7 days), reviewed monthly; occasional price changes |
| `inventory_snapshots` | item x day | start-of-day stock; real demand is allocated from stock, so stock-outs happen when real demand beats the simulated stock |
| `purchase_orders`, `po_lines` | one PO per supplier per day with reorders | raised when on hand + on order falls to the reorder point, rounded up to the pack size |
| `po_receipts` | one receipt per PO line | arrival = promised date, or 1 to 10 days late per the supplier's on-time rate; 18% of lines arrive short, 3% slightly over (within 5%) |
| `shipments` | one per real invoice | carrier picked by destination zone; quote = base fee + rate per kg |
| `deliveries` | one per shipment | on time, or 1 to 5 days late per the carrier's late rate |
| `freight_bills` | weekly carrier invoice, one line per shipment | billed = quote, except for the planted errors below |

## Planted flaws

| Flaw | Where | Handled in |
|---|---|---|
| Duplicate rows (about 1%) | most daily exports | `keep_latest()` macro in staging |
| Re-sent files (about 0.5%) | any daily export, one day later with `_resend` | `keep_latest()`, loader file log |
| Late files (about 3%) | released 1 to 3 days after the data date | loader picks them up by release folder; incremental models filter on load time |
| Renamed columns from 2011-03-01 | `inventory_snapshots`, `po_lines`, `purchase_orders` | `coalesce()` of old and new names in staging |
| Three date formats | `DD/MM/YYYY` before the upgrade, ISO after, `DD-Mon-YYYY` on freight bills | `parse_any_date()` macro |
| Messy stock codes (about 1%) | `inventory_snapshots` | `clean_code()` macro |

## Planted freight billing errors

| Carrier | Error | Rate |
|---|---|---|
| EuroLink Cargo | 12% fuel surcharge added to the bill | about 6% of its shipments |
| SwiftFreight | new rate card (+7%) billed from 2011-06-01 but never loaded into the quote table | every shipment from that date |
| Any carrier | one-off keying error (+GBP 5, 10 or 20) | about 0.4% |

The generator writes an answer key to `data/cache/planted_freight_errors.csv`, and CI
checks that `fct_shipments.is_billing_exception` catches at least 95% of them with at
least 95% precision. Any freight "finding" in the report is therefore a check that the
pipeline catches known errors, not a discovery about a real company.
