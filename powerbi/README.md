# Power BI report

A four-page Power BI report on the dbt **marts** in BigQuery (plus `ml.customer_scores` from the
Python job). It never reads raw or staging tables.

The report is built from code: `build_report.py` writes the whole Power BI Project (PBIP) as text,
the semantic model as TMDL and every visual as a PBIR `visual.json`. Nothing is clicked together
in Desktop, so the model, the DAX and the layout can be reviewed in Git and rebuilt the same way.

```
powerbi/retail-ops.pbip              open this in Power BI Desktop
powerbi/retail-ops.SemanticModel/    11 tables (BigQuery import), 12 relationships, 43 DAX measures
powerbi/retail-ops.Report/           4 pages
powerbi/build_report.py              the generator (python powerbi/build_report.py)
powerbi/tools/validate_pbir.py       checks every report file against Microsoft's JSON schemas
```

## Pages

| Page | Data | Question |
|---|---|---|
| Sales & returns | real | How much do we sell, when does demand peak, and is the returns number telling the truth? |
| Inventory health | synthetic stock, real demand | What is running low, and how often do we run out? |
| Suppliers & freight | synthetic | Which suppliers deliver late, and which carriers bill more than they quote? |
| Customers | real | Who are the customers worth keeping, and who is about to stop buying? |

Each page has its own filter row and a Reset button, a "?" on every visual that explains each field,
the data dates in the header, and a footer that says which data is real and which is synthetic.
The two synthetic pages say so next to the page title.

## Layout and colour

- **No empty strips.** Table columns are sized to fill their visual (`columnWidth` per column), and a
  narrow table gets a companion beside it instead of white space: a rate chart above the returns
  table, a "what to do first" note under the carrier scorecard, overbilled-by-month next to the
  dispute list, a retention curve and month-1 trend next to the cohort heatmap, revenue at risk by
  segment next to the win-back list.
- **One palette**, checked with the dataviz skill's `validate_palette.js` (colour-blind and
  normal-vision separation pass): one blue accent for every single-series chart, grey for context
  (last year, counts), categorical slots in a fixed order for multi-series charts, and each carrier
  keeps its colour on every visual. The cohort heatmap is one blue ramp from 0 to 50% (month 0,
  always 100%, is left out so the shades spread). Red and amber appear only on bad cells: days of
  cover under 7 and under 14.
- The reorder list shows selling items only (units/day above 0); items with no demand have no days
  of cover and used to fill the top of the list.

## Model

- **Source:** `GoogleBigQuery.Database` with `BillingProject` set to the project in the `BqProject`
  expression (change it there to point the whole model at another project). `UseStorageApi = false`,
  because the free BigQuery sandbox has no billing for the Storage Read API.
- **Import mode.** Order and return lines are filtered to product lines in Power Query (the filter
  folds into the BigQuery query), and only the columns the report uses are loaded.
- **Star schema:** facts (`fct_order_lines`, `fct_returns`, `fct_inventory_daily`,
  `fct_purchase_orders`, `fct_shipments`) to dimensions (`dim_date`, `dim_product`, `dim_supplier`,
  `dim_customer`), many-to-one and single direction. `dim_product` filters through to
  `dim_supplier`, so the supplier slicer works on stock too. `dim_date` is marked as the date table.
- **Measures** live in `_Measures`, in display folders: Sales, Inventory, Purchasing, Freight,
  Customers. Examples: return rate with and without bulk cancellations, last year by `DATEADD`,
  top-10 with `RANKX` over `ALLSELECTED`, "last day shown" stock measures, revenue at risk
  (revenue x churn probability).

## Rebuild

```bash
python powerbi/build_report.py           # writes powerbi/retail-ops.*
python powerbi/tools/validate_pbir.py powerbi
```

Rebuilding replaces the model and the pages, so make lasting changes in `build_report.py`, not in
Desktop. Close Power BI Desktop first.

## Open, refresh and export (Power BI Desktop)

1. Open `retail-ops.pbip`. The first time, Desktop asks to sign in to Google BigQuery: choose
   **Organizational account → Sign in** with the Google account that owns the project, then
   **Connect**.
2. **Home → Refresh.** The first refresh takes a few minutes (about a million order lines).
3. **File → Export → Export to PDF** → save as `powerbi/retail-ops.pdf`.
4. **File → Save.** Desktop writes back into the same PBIP folders.

The page screenshots in `powerbi/screenshots/` are rendered from the PDF.
