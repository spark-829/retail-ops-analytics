"""Generate SYNTHETIC ERP exports keyed to the real Online Retail II orders.

Everything this script writes is synthetic. Suppliers, purchase orders, stock
levels, shipments and freight bills are simulated; only the stock codes, the
daily demand and the invoices they are keyed to come from the real dataset.

The exports imitate a small wholesaler's ERP and carry deliberate flaws:
- duplicate rows inside files, and whole files re-sent under a new name;
- late-arriving files (released 1 to 3 days after their data date);
- an "ERP upgrade" on 2011-03-01 that renames columns and switches date format
  from DD/MM/YYYY to ISO; carrier freight bills use DD-Mon-YYYY;
- stock codes with stray spaces and lower case, blank values.
It also plants freight billing errors so the shipments mart has real exceptions
to find (see docs/synthetic-data.md).

Output layout: data/landing/erp/<table>/<release_date>/<table>_<data_date>[ _resend].csv
The loader only picks up files whose release folder is on or before the as-of date.

Usage: python -m ingest.generate_erp
"""
from __future__ import annotations

import hashlib
import logging
import math
import shutil
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from ingest.config import CACHE_DIR, DATASET_END, DATASET_START, LANDING_DIR, SEED

OUT = LANDING_DIR / "erp"
UPGRADE_DATE = date(2011, 3, 1)
N_TRACKED_SKUS = 500
PRODUCT_CODE = r"^\d{5}[A-Za-z]{0,2}$"

log = logging.getLogger("generate")

SUPPLIERS = [
    # id, name, country, promised lead days, on-time probability, mean fill when short
    ("SUP01", "Halden Giftware Ltd", "United Kingdom", 7, 0.93, 0.96),
    ("SUP02", "Crestmoor Packaging", "United Kingdom", 5, 0.97, 0.99),
    ("SUP03", "Larkfield Home & Garden", "United Kingdom", 10, 0.85, 0.92),
    ("SUP04", "Brightwater Ceramics", "Portugal", 14, 0.80, 0.90),
    ("SUP05", "Nordvik Textiles AS", "Norway", 12, 0.88, 0.95),
    ("SUP06", "Kestrel Paper Goods", "United Kingdom", 6, 0.95, 0.98),
    ("SUP07", "Ostara Candle Works", "Netherlands", 9, 0.90, 0.94),
    ("SUP08", "Shenmao Trading Co", "China", 35, 0.70, 0.88),
    ("SUP09", "Vellum & Thread", "United Kingdom", 8, 0.91, 0.97),
    ("SUP10", "Marisol Imports", "Spain", 16, 0.78, 0.91),
    ("SUP11", "Thornbury Metalcraft", "United Kingdom", 11, 0.89, 0.93),
    ("SUP12", "Pinecrest Toys", "Germany", 13, 0.86, 0.95),
]

# carrier -> (zones served, base fee GBP, per kg GBP, service days, late probability)
CARRIERS = {
    "Albion Couriers": ({"UK"}, 4.20, 0.38, 2, 0.06),
    "Parcelway": ({"UK"}, 3.80, 0.42, 2, 0.10),
    "EuroLink Cargo": ({"EU"}, 9.50, 0.95, 4, 0.13),
    "SwiftFreight": ({"EU", "ROW"}, 11.00, 1.20, 6, 0.11),
}
EU = {
    "Austria", "Belgium", "Channel Islands", "Cyprus", "Czech Republic", "Denmark", "EIRE",
    "Finland", "France", "Germany", "Greece", "Iceland", "Italy", "Lithuania", "Malta",
    "Netherlands", "Norway", "Poland", "Portugal", "Spain", "Sweden", "Switzerland",
}


@dataclass
class Item:
    sku: str
    description: str
    supplier: tuple
    unit_cost: float
    list_price: float
    pack_size: int
    weight_kg: float
    reorder_point: int = 0
    order_up_to: int = 0
    last_modified: date = DATASET_START


def fmt_date(d: date, data_date: date) -> str:
    """ERP date format: DD/MM/YYYY before the upgrade, ISO after."""
    return d.isoformat() if data_date >= UPGRADE_DATE else d.strftime("%d/%m/%Y")


def zone(country: str) -> str:
    if country == "United Kingdom":
        return "UK"
    return "EU" if country in EU else "ROW"


class Writer:
    """Writes export files and applies the file-level flaws."""

    def __init__(self, rng: np.random.Generator):
        self.rng = rng
        self.files = 0
        self.rows = defaultdict(int)

    def write(self, table: str, data_date: date, rows: list[dict], *, dup_rate=0.01, late_rate=0.03, tag=""):
        if not rows:
            return
        df = pd.DataFrame(rows)
        if dup_rate and len(df) > 5:
            dups = df.sample(frac=dup_rate, random_state=int(self.rng.integers(1 << 31)))
            df = pd.concat([df, dups]).sort_index(kind="stable")
        release = data_date
        if self.rng.random() < late_rate:
            release = data_date + timedelta(days=int(self.rng.integers(1, 4)))
        self._save(table, data_date, release, df, "", tag)
        if self.rng.random() < 0.005:  # the same file sent again a day later
            self._save(table, data_date, release + timedelta(days=1), df, "_resend", tag)

    def _save(self, table, data_date, release, df, suffix, tag):
        prefix = f"{table}_{tag}" if tag else table
        path = OUT / table / release.isoformat() / f"{prefix}_{data_date.isoformat()}{suffix}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(path, index=False)
        self.files += 1
        self.rows[table] += len(df)


def load_orders() -> pd.DataFrame:
    """Read the real orders in a canonical form, so the output never depends on the
    row order or number formatting of the cached copy."""
    df = pd.read_parquet(CACHE_DIR / "online_retail_ii.parquet")
    df = df.drop(columns=["source_sheet"], errors="ignore").fillna("").astype(str)
    df["Customer ID"] = df["Customer ID"].str.strip().str.replace(r"\.0$", "", regex=True)
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    df["Quantity"] = pd.to_numeric(df["Quantity"], errors="coerce")
    df["Price"] = pd.to_numeric(df["Price"], errors="coerce").round(4)
    df["StockCode"] = df["StockCode"].str.strip().str.upper()
    df = df.sort_values(["InvoiceDate", "Invoice", "StockCode", "Quantity", "Price", "Description",
                         "Customer ID", "Country"], kind="mergesort", na_position="first").reset_index(drop=True)
    df["day"] = df["InvoiceDate"].dt.date
    fingerprint = hashlib.sha256(pd.util.hash_pandas_object(
        df[["Invoice", "StockCode", "Quantity", "Price", "Customer ID"]], index=False).values.tobytes()).hexdigest()
    log.info("input rows=%d fingerprint=%s", len(df), fingerprint[:16])
    return df


def build_items(sales: pd.DataFrame, rng) -> dict[str, Item]:
    counts = sales.groupby("StockCode").size().reset_index(name="n")
    top = counts.sort_values(["n", "StockCode"], ascending=[False, True], kind="mergesort").head(N_TRACKED_SKUS)["StockCode"]
    items = {}
    for i, sku in enumerate(sorted(top)):
        s = sales[sales["StockCode"] == sku]
        desc = s["Description"].dropna().mode()
        price = float(s["Price"].median())
        items[sku] = Item(
            sku=sku,
            description=str(desc.iloc[0]).strip() if len(desc) else "",
            supplier=SUPPLIERS[int(rng.integers(len(SUPPLIERS)))],
            unit_cost=round(price * rng.uniform(0.42, 0.6), 2),
            list_price=round(price, 2),
            pack_size=int(rng.choice([1, 6, 12, 24, 48])),
            weight_kg=round(float(rng.uniform(0.05, 0.9)), 3),
        )
    return items


def review_item(item: Item, avg_daily: float, today: date, rng) -> bool:
    """Monthly planning review. Returns True when the item master changed."""
    lead = item.supplier[3]
    rop = int(math.ceil(avg_daily * (lead + 7)))
    out = int(math.ceil(avg_daily * (lead + 28))) + item.pack_size
    changed = False
    if item.reorder_point == 0 or abs(rop - item.reorder_point) > 0.10 * max(item.reorder_point, 1):
        item.reorder_point, item.order_up_to, changed = rop, max(out, rop + item.pack_size), True
    if today > DATASET_START and rng.random() < 0.05:  # supplier price change
        item.unit_cost = round(item.unit_cost * rng.uniform(0.95, 1.10), 2)
        item.list_price = round(item.list_price * rng.uniform(0.97, 1.08), 2)
        changed = True
    if changed:
        item.last_modified = today
    return changed


def simulate(orders: pd.DataFrame, rng, writer: Writer) -> None:
    valid = orders[
        orders["StockCode"].str.match(PRODUCT_CODE)
        & ~orders["Invoice"].astype(str).str.startswith("C")
        & (orders["Quantity"] > 0)
        & (orders["Price"] > 0)
    ]
    items = build_items(valid, rng)
    tracked = valid[valid["StockCode"].isin(items)]
    demand = tracked.groupby(["StockCode", "day"])["Quantity"].sum().to_dict()
    days = [DATASET_START + timedelta(n) for n in range((DATASET_END - DATASET_START).days + 1)]

    def avg_demand(sku, end, window=56):
        start = max(end - timedelta(window), DATASET_START)
        span = max((end - start).days, 28)
        total = sum(demand.get((sku, start + timedelta(k)), 0) for k in range((end - start).days or 28))
        return total / span

    on_hand = {}
    open_po = {}  # sku -> receipt dict
    receipts_due = defaultdict(list)
    po_seq = 0

    for d in days:
        # monthly item review (first day of month), then weekly item master export (Mondays)
        if d.day == 1 or d == DATASET_START:
            for it in items.values():
                review_item(it, avg_demand(it.sku, d if d > DATASET_START else d + timedelta(56)), d, rng)
                on_hand.setdefault(it.sku, it.order_up_to)
        if d.weekday() == 0 or d == DATASET_START:
            writer.write("items", d, [item_row(it, d) for it in items.values()], dup_rate=0, late_rate=0.02)
        if d.day == 1 or d == DATASET_START:
            writer.write("suppliers", d, [supplier_row(s, d) for s in SUPPLIERS], dup_rate=0, late_rate=0)

        # receipts arriving today
        rec_rows = []
        for r in receipts_due.pop(d, []):
            on_hand[r["sku"]] += r["qty_received"]
            open_po.pop(r["sku"], None)
            rec_rows.append(receipt_row(r, d))
        writer.write("po_receipts", d, rec_rows)

        # inventory snapshot taken at start of day, then today's demand is allocated
        snap, new_lines = [], defaultdict(list)
        for it in items.values():
            want = int(demand.get((it.sku, d), 0))
            oh = on_hand[it.sku]
            allocated = min(want, oh)
            on_order = open_po[it.sku]["qty_ordered"] if it.sku in open_po else 0
            snap.append(inventory_row(it, d, oh, allocated, on_order, rng))
            on_hand[it.sku] = oh - allocated
            if rng.random() < 0.002:  # stock count adjustment / shrinkage
                on_hand[it.sku] = max(on_hand[it.sku] - int(rng.integers(1, 6)), 0)
            if it.sku not in open_po and on_hand[it.sku] + on_order <= it.reorder_point:
                qty = it.order_up_to - on_hand[it.sku]
                qty = int(math.ceil(max(qty, it.pack_size) / it.pack_size) * it.pack_size)
                new_lines[it.supplier[0]].append((it, qty))
        writer.write("inventory_snapshots", d, snap)

        # raise one purchase order per supplier for today's reorder lines
        po_rows, line_rows = [], []
        for sup_id, lines in sorted(new_lines.items()):
            po_seq += 1
            po_id = f"PO{po_seq:06d}"
            sup = lines[0][0].supplier
            promised = d + timedelta(days=sup[3])
            po_rows.append(po_row(po_id, sup, d, promised))
            for n, (it, qty) in enumerate(lines, 1):
                late = rng.random() > sup[4]
                delay = int(rng.integers(1, 11)) if late else -int(rng.integers(0, 3))
                arrive = max(promised + timedelta(days=delay), d + timedelta(days=1))
                roll = rng.random()
                if roll < 0.18:  # short shipment
                    got = int(qty * min(rng.normal(sup[5], 0.04), 0.99))
                elif roll < 0.21:  # small over-delivery, within 5% tolerance
                    got = int(qty * rng.uniform(1.0, 1.05))
                else:
                    got = qty
                r = {"po_id": po_id, "line_no": n, "sku": it.sku, "qty_ordered": qty, "qty_received": max(got, 0)}
                open_po[it.sku] = r
                if arrive <= DATASET_END:
                    receipts_due[arrive].append(r)
                line_rows.append(po_line_row(r, it, d))
        writer.write("purchase_orders", d, po_rows, dup_rate=0)
        writer.write("po_lines", d, line_rows)


def item_row(it: Item, d: date) -> dict:
    row = {
        "item_code": dirty_sku(it.sku, d),
        "item_desc": it.description,
        "supplier_id": it.supplier[0],
        "unit_cost_gbp": f"{it.unit_cost:.2f}",
        "list_price_gbp": f"{it.list_price:.2f}",
        "pack_size": it.pack_size,
        "weight_kg": it.weight_kg,
        "reorder_point": it.reorder_point,
        "order_up_to": it.order_up_to,
        "last_modified": fmt_date(it.last_modified, d),
    }
    return row


def supplier_row(s, d: date) -> dict:
    return {"supplier_id": s[0], "supplier_name": s[1], "country": s[2],
            "lead_time_days": s[3], "payment_terms": "30 days" if s[2] == "United Kingdom" else "45 days",
            "extract_date": fmt_date(d, d)}


def inventory_row(it: Item, d: date, oh: int, allocated: int, on_order: int, rng) -> dict:
    if d >= UPGRADE_DATE:  # renamed columns after the ERP upgrade
        return {"snapshot_date": fmt_date(d, d), "item_code": dirty_sku(it.sku, d, rng),
                "on_hand_qty": oh, "allocated_qty": allocated, "on_order_qty": on_order,
                "reorder_point": it.reorder_point, "warehouse": "BRS-01"}
    return {"snapshot_date": fmt_date(d, d), "item_code": dirty_sku(it.sku, d, rng),
            "qty_on_hand": oh, "qty_allocated": allocated, "qty_on_order": on_order,
            "reorder_point": it.reorder_point, "warehouse": "BRS-01"}


def po_row(po_id, sup, d, promised) -> dict:
    key = "promise_dt" if d >= UPGRADE_DATE else "promised_date"
    return {"po_number": po_id, "supplier_id": sup[0], "order_date": fmt_date(d, d),
            key: fmt_date(promised, d), "currency": "GBP", "buyer": "planning"}


def po_line_row(r: dict, it: Item, d: date) -> dict:
    key = "ordered_qty" if d >= UPGRADE_DATE else "qty_ordered"
    return {"po_number": r["po_id"], "line_no": r["line_no"], "item_code": it.sku,
            key: r["qty_ordered"], "unit_cost_gbp": f"{it.unit_cost:.2f}"}


def receipt_row(r: dict, d: date) -> dict:
    return {"po_number": r["po_id"], "line_no": r["line_no"], "item_code": r["sku"],
            "received_date": fmt_date(d, d), "qty_received": r["qty_received"]}


def dirty_sku(sku: str, d: date, rng=None) -> str:
    if rng is not None and rng.random() < 0.01:
        return f" {sku.lower()} "
    return sku


def shipments(orders: pd.DataFrame, rng, writer: Writer) -> None:
    """One outbound shipment per real (non-cancelled) invoice, plus deliveries and freight bills."""
    sales = orders[~orders["Invoice"].astype(str).str.startswith("C") & (orders["Quantity"] > 0)].copy()
    weights = {}

    def weight(sku):
        if sku not in weights:
            weights[sku] = 0.05 + (hash_int(sku) % 850) / 1000
        return weights[sku]

    sales["kg"] = sales["Quantity"] * sales["StockCode"].map(weight)
    inv = (sales.groupby("Invoice")
           .agg(day=("day", "min"), customer=("Customer ID", "first"), country=("Country", "first"),
                kg=("kg", "sum"), units=("Quantity", "sum"))
           .reset_index().sort_values(["day", "Invoice"]))

    by_ship, by_delivery, bills = defaultdict(list), defaultdict(list), defaultdict(list)
    for n, row in enumerate(inv.itertuples(index=False), 1):
        z = zone(row.country)
        options = [c for c, v in CARRIERS.items() if z in v[0]]
        carrier = options[int(rng.integers(len(options)))]
        _, base, per_kg, service, late_p = CARRIERS[carrier]
        ship = row.day + timedelta(days=int(rng.choice([0, 1, 2], p=[0.6, 0.3, 0.1])))
        promised = ship + timedelta(days=service + (2 if z == "ROW" else 0))
        late = rng.random() < late_p
        delivered = promised + timedelta(days=int(rng.integers(1, 6))) if late else \
            promised - timedelta(days=int(rng.choice([0, 0, 1])))
        kg = round(min(float(row.kg), 2000.0), 2)
        quoted = round(base + per_kg * kg, 2)
        billed, reason = planted_billing(carrier, ship, quoted, rng)
        sid = f"SHP{n:07d}"
        if ship <= DATASET_END:
            by_ship[ship].append({
                "shipment_id": sid, "invoice_no": row.Invoice,
                "customer_id": "" if pd.isna(row.customer) else row.customer,
                "ship_to_country": row.country, "carrier": carrier, "ship_date": fmt_date(ship, ship),
                "promised_delivery": fmt_date(promised, ship), "weight_kg": kg, "units": int(row.units),
                "freight_quoted_gbp": f"{quoted:.2f}"})
        if delivered <= DATASET_END:
            by_delivery[delivered].append({"shipment_id": sid, "carrier": carrier,
                                           "delivered_date": fmt_date(delivered, delivered), "pod_signed": "Y"})
        # carriers bill weekly, on the Monday after the ship week
        bill_day = ship + timedelta(days=7 - ship.weekday())
        if bill_day <= DATASET_END:
            bills[(carrier, bill_day)].append({
                "carrier": carrier, "bill_ref": f"{carrier[:3].upper()}-{bill_day:%Y%m%d}",
                "shipment_id": sid, "ship_date": bill_day_fmt(ship), "amount_billed_gbp": f"{billed:.2f}",
                "_planted": reason})

    for d, rows in sorted(by_ship.items()):
        writer.write("shipments", d, rows)
    for d, rows in sorted(by_delivery.items()):
        writer.write("deliveries", d, rows)
    planted = []
    for (carrier, d), rows in sorted(bills.items()):
        planted += [{"shipment_id": r["shipment_id"], "carrier": carrier, "reason": r["_planted"]}
                    for r in rows if r["_planted"]]
        for r in rows:
            r.pop("_planted")
        writer.write("freight_bills", d, rows, dup_rate=0.004, tag=carrier.lower().replace(" ", "_"))
    # answer key for the billing-exception test (kept outside the landing area)
    pd.DataFrame(planted).to_csv(CACHE_DIR / "planted_freight_errors.csv", index=False)


def planted_billing(carrier: str, ship: date, quoted: float, rng) -> tuple[float, str]:
    """Planted errors: EuroLink applies a 12% fuel surcharge to ~6% of shipments;
    SwiftFreight bills a new rate card (+7%) from 2011-06-01 that was never loaded
    into the quoting table; everything else gets rare one-off keying errors."""
    if carrier == "EuroLink Cargo" and rng.random() < 0.06:
        return round(quoted * 1.12, 2), "fuel_surcharge"
    if carrier == "SwiftFreight" and ship >= date(2011, 6, 1):
        return round(quoted * 1.07, 2), "rate_card_drift"
    if rng.random() < 0.004:
        return round(quoted + float(rng.choice([5, 10, 20])), 2), "keying_error"
    return quoted, ""


def bill_day_fmt(d: date) -> str:
    return d.strftime("%d-%b-%Y")  # carriers use 05-Jan-2011


def hash_int(s: str) -> int:
    h = 2166136261
    for ch in s:
        h = ((h ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return h


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    if OUT.exists():
        shutil.rmtree(OUT)  # output is fully reproducible from the seed
    rng = np.random.default_rng(SEED)
    orders = load_orders()
    writer = Writer(rng)
    simulate(orders, rng, writer)
    shipments(orders, rng, writer)
    log.info("wrote %d files", writer.files)
    for table, n in sorted(writer.rows.items()):
        log.info("  %-22s rows=%d", table, n)


if __name__ == "__main__":
    main()
