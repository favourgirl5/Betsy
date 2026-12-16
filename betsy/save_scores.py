"""
Betsy saves one supplier score record per finished purchase order.
A PO is 'finished' when it has a goods receipt AND an accepted or rejected invoice.
Each PO is recorded only once, so the list builds up a history over time (FR5, FR20).

Usage:
    python betsy/save_scores.py          (dry run, shows what would be saved)
    python betsy/save_scores.py --send   (saves to SharePoint)
"""
import sys
from datetime import date

from gateway import get_data, save_scores
from stock_check import SIMULATION_DATE, to_local_date


def as_date(value):
    try:
        d = to_local_date(value)
        return d.date() if hasattr(d, "date") else d
    except Exception:
        return date.fromisoformat(str(value)[:10])


def choice_value(field):
    if isinstance(field, dict):
        return field.get("Value")
    return field


def build_records(data):
    recorded = {r.get("purchase_orderno") for r in data.get("supplier_score", [])}
    pos = {po["purchase_orderno"]: po for po in data["purchaseorder"]}

    receipts = {}
    for r in data["receipts"]:
        if r.get("delivery_date"):
            receipts[r["purchase_orderno"]] = r

    invoices = {}
    for inv in data["Registration"]:
        status = (choice_value(inv.get("status")) or "").lower()
        if status in ("accepted", "rejected"):
            invoices[inv.get("purchase_orderno")] = inv  # latest final invoice wins

    records = []
    for po_no, po in pos.items():
        if po_no in recorded or po_no not in receipts or po_no not in invoices:
            continue
        if not po.get("delivery_date"):
            continue

        inv = invoices[po_no]
        status = choice_value(inv.get("status")).lower()
        notes = (inv.get("Notes") or "").lower()
        quantity_problem = status == "rejected" and "quantit" in notes

        records.append({
            "supplier": po["supplier"],
            "purchase_orderno": po_no,
            "on_time": as_date(receipts[po_no]["delivery_date"]) <= as_date(po["delivery_date"]),
            "complete": not quantity_problem,
            "invoice_correct": status == "accepted" or quantity_problem,
            "recorded_at": SIMULATION_DATE.isoformat(),
        })
    return records


if __name__ == "__main__":
    send = "--send" in sys.argv
    records = build_records(get_data())

    print(f"Supplier score records for {SIMULATION_DATE}: {len(records)} new")
    for r in records:
        print(f"  PO {r['purchase_orderno']} {r['supplier']}: "
              f"on time {r['on_time']}, complete {r['complete']}, invoice correct {r['invoice_correct']}")

    if records and send:
        save_scores({"scores": records})
        print("  Saved to SharePoint.")
    elif records:
        print("  Dry run - nothing saved. Use --send to save.")