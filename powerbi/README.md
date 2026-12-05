# Power BI report: build guide

The report reads the dbt **marts** in BigQuery (and `ml.customer_scores` from the Python job),
never the raw or staging tables. Save it as a Power BI Project (`.pbip`) in this folder so the
model and report are reviewable in Git, and export a PDF and one screenshot per page here.

## 1. Connect

1. Power BI Desktop → **Get data** → **Google BigQuery** → **Connect** → sign in with the Google
   account that owns project `retail-ops-1205-9343`.
2. Expand `retail-ops-1205-9343` → `marts` and tick: `dim_date`, `dim_product`, `dim_customer`,
   `dim_supplier`, `fct_order_lines`, `fct_returns`, `fct_inventory_daily`, `fct_purchase_orders`,
   `fct_shipments`, `fct_customer_cohorts`. Expand `ml` and tick `customer_scores`.
3. **Load** in **Import** mode.
4. Mark `dim_date` as the date table (Table tools → Mark as date table → `date_day`).

## 2. Relationships (single direction, many-to-one)

| From | To |
|---|---|
| `fct_order_lines[invoice_date]` | `dim_date[date_day]` |
| `fct_order_lines[stock_code]` | `dim_product[stock_code]` |
| `fct_order_lines[customer_id]` | `dim_customer[customer_id]` |
| `fct_returns[invoice_date]` | `dim_date[date_day]` |
| `fct_returns[stock_code]` | `dim_product[stock_code]` |
| `fct_inventory_daily[snapshot_date]` | `dim_date[date_day]` |
| `fct_inventory_daily[stock_code]` | `dim_product[stock_code]` |
| `fct_purchase_orders[order_date]` | `dim_date[date_day]` |
| `fct_purchase_orders[stock_code]` | `dim_product[stock_code]` |
| `fct_purchase_orders[supplier_id]` | `dim_supplier[supplier_id]` |
| `fct_shipments[ship_date]` | `dim_date[date_day]` |
| `fct_shipments[customer_id]` | `dim_customer[customer_id]` |
| `customer_scores[customer_id]` | `dim_customer[customer_id]` (one-to-one) |

## 3. Measures (put them in a `_Measures` table)

```DAX
Net Revenue = SUM ( fct_order_lines[line_amount_gbp] )
Gross Sales = CALCULATE ( SUM ( fct_order_lines[line_amount_gbp] ), fct_order_lines[line_type] = "sale" )
Returns = - CALCULATE ( SUM ( fct_order_lines[line_amount_gbp] ), fct_order_lines[line_type] = "return" )
Return Rate = DIVIDE ( [Returns], [Gross Sales] )
Orders = CALCULATE ( DISTINCTCOUNT ( fct_order_lines[invoice_no] ), fct_order_lines[line_type] = "sale" )
Average Order Value = DIVIDE ( [Gross Sales], [Orders] )
Customers = CALCULATE ( DISTINCTCOUNT ( fct_order_lines[customer_id] ), fct_order_lines[line_type] = "sale", NOT ISBLANK ( fct_order_lines[customer_id] ) )
Net Revenue LY = CALCULATE ( [Net Revenue], SAMEPERIODLASTYEAR ( dim_date[date_day] ) )
Net Revenue YoY % = DIVIDE ( [Net Revenue] - [Net Revenue LY], [Net Revenue LY] )

Item Days = COUNTROWS ( fct_inventory_daily )
Stock-out Rate = DIVIDE ( CALCULATE ( [Item Days], fct_inventory_daily[is_stockout] = TRUE () ), [Item Days] )
Below Reorder Point % = DIVIDE ( CALCULATE ( [Item Days], fct_inventory_daily[is_below_reorder_point] = TRUE () ), [Item Days] )
Avg Days of Cover = AVERAGE ( fct_inventory_daily[days_of_cover] )
Items Below ROP (last day) =
    VAR d = MAX ( fct_inventory_daily[snapshot_date] )
    RETURN CALCULATE ( [Item Days], fct_inventory_daily[snapshot_date] = d, fct_inventory_daily[is_below_reorder_point] = TRUE () )

PO Lines Received = CALCULATE ( COUNTROWS ( fct_purchase_orders ), fct_purchase_orders[is_received] = TRUE () )
Supplier On-time % = DIVIDE ( CALCULATE ( COUNTROWS ( fct_purchase_orders ), fct_purchase_orders[is_on_time] = TRUE () ), [PO Lines Received] )
Supplier In-full % = DIVIDE ( CALCULATE ( COUNTROWS ( fct_purchase_orders ), fct_purchase_orders[is_in_full] = TRUE () ), [PO Lines Received] )
Fill Rate = DIVIDE ( SUM ( fct_purchase_orders[qty_received] ), CALCULATE ( SUM ( fct_purchase_orders[qty_ordered] ), fct_purchase_orders[is_received] = TRUE () ) )
Avg Lead Time (days) = AVERAGE ( fct_purchase_orders[lead_time_days] )

Shipments = COUNTROWS ( fct_shipments )
Delivery On-time % = DIVIDE ( CALCULATE ( [Shipments], fct_shipments[is_on_time] = TRUE () ), CALCULATE ( [Shipments], fct_shipments[is_delivered] = TRUE () ) )
Freight Quoted = SUM ( fct_shipments[freight_quoted_gbp] )
Freight Billed = SUM ( fct_shipments[freight_billed_gbp] )
Billing Exceptions = CALCULATE ( [Shipments], fct_shipments[is_billing_exception] = TRUE () )
Overbilled Amount = CALCULATE ( SUM ( fct_shipments[freight_variance_gbp] ), fct_shipments[is_billing_exception] = TRUE (), fct_shipments[freight_variance_gbp] > 0 )

Scored Customers = COUNTROWS ( customer_scores )
Avg Churn Probability = AVERAGE ( customer_scores[churn_probability_90d] )
Segment Revenue = SUM ( customer_scores[monetary_gbp] )
Retention Rate = AVERAGE ( fct_customer_cohorts[retention_rate] )
```

## 4. Pages

| Page | Visuals |
|---|---|
| **Sales & returns** (real data) | cards: Net Revenue, Orders, Average Order Value, Return Rate; line: Net Revenue by `year_month` with Net Revenue LY; bar: top 10 products by Returns; map or bar: Net Revenue by country (excluding UK); slicer: `dim_product[line_category]` (default `product`) |
| **Inventory health** (synthetic stock, real demand) | cards: Stock-out Rate, Below Reorder Point %, Items Below ROP (last day), Avg Days of Cover; line: Stock-out Rate by month; table: items with lowest days of cover (stock code, description, on hand, reorder point, days of cover); slicer: supplier |
| **Suppliers & freight** (synthetic) | bar: Supplier On-time % and Fill Rate by supplier; scatter: Avg Lead Time vs On-time % by supplier; clustered bar: Freight Quoted vs Billed by carrier; card: Overbilled Amount; table: billing exceptions (shipment, carrier, ship date, quoted, billed, variance) |
| **Customers** (real data) | bar: Scored Customers and Segment Revenue by `rfm_segment`; matrix: `fct_customer_cohorts` with `cohort_month` rows, `months_since_first_order` columns and Retention Rate values (conditional formatting); histogram or table: customers by churn probability band |

## 5. Labels (required)

Put a text box in the footer of every page:

> Orders: UCI Online Retail II (real, Dec 2009 to Dec 2011, CC BY 4.0). Suppliers, stock,
> purchase orders, shipments and freight bills: **synthetic**, generated by this project.
> Built on dbt marts in BigQuery. Personal portfolio project.

On the two synthetic pages, add "Synthetic data" to the page title.

## 6. Save and export

1. File → Save as → **Power BI Project (.pbip)** → this `powerbi/` folder, name `retail-ops`.
2. File → Export → PDF → `powerbi/retail-ops.pdf`.
3. One screenshot per page: `powerbi/page-1-sales.png` and so on.
