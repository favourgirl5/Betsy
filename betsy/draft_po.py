"""Betsy drafts purchase orders: stock check -> supplier choice -> draft PO in SharePoint.

Run without arguments for a dry run (prints the POs only).
Run with --send to save them in SharePoint as drafts for the manager to approve.
Betsy can only draft; nothing goes to a supplier until the manager approves (NFR1).
If the manager rejected an earlier order for a title, Betsy follows the manager's note.
Titles going to the same supplier are combined into one PO with several lines.
"""
import sys
from datetime import timedelta

from gateway import create_po, get_data
from stock_check import SIMULATION_DATE, check_stock, open_order_isbns
from supplier_choice import choose_supplier
from supplier_options import supplier_options
from supplier_score import supplier_scores

TARGET_STOCK = 30   # keep 30 copies of each title; order the difference


def next_po_number(po_lines, purchase_orders):
    """Next PO number: highest existing number (headers and lines) + 1."""
    numbers = [int(row["purchase_orderno"]) for row in list(po_lines) + list(purchase_orders)
               if str(row.get("purchase_orderno", "")).isdigit()]
    return max(numbers, default=90000000) + 1


def manager_feedback(purchase_orders, po_lines, isbn):
    """Return the manager's latest note for this title, but only if it is still relevant:
    a rejection or cancellation that no newer approved order has followed."""
    po_numbers = {line["purchase_orderno"] for line in po_lines if line["item_code"] == isbn}
    orders = sorted(
        (po for po in purchase_orders if po["purchase_orderno"] in po_numbers),
        key=lambda po: po["purchase_orderno"],
        reverse=True,
    )
    for po in orders:
        status = (po.get("status") or {}).get("Value")
        if status == "draft":
            continue
        if status in ("rejected", "cancelled") and po.get("manager_note"):
            return po["manager_note"]
        return None  # a newer order was approved, so older notes are already handled
    return None


def order_quantity(result, choice):
    """Default: order up to TARGET_STOCK. The manager's feedback may ask for another amount (1-200)."""
    asked = choice.get("quantity")
    if isinstance(asked, (int, float)) and 1 <= asked <= 200:
        return int(asked)
    return max(TARGET_STOCK - int(result["stock"]), 1)


def build_line(result, choice):
    """One PO line for one title."""
    quantity = order_quantity(result, choice)
    return {
        "item_code": result["isbn"],
        "description": result["title"],
        "quantity": quantity,
        "unit_price": choice["price_cents"] / 100,
        "linetotal": round(quantity * choice["price_cents"] / 100, 2),
    }


def build_po(po_number, supplier, picks):
    """One PO per supplier, with a line for every title Betsy chose that supplier for.

    picks: list of (result, choice) for this supplier.
    """
    lines = [build_line(r, c) for r, c in picks]
    delivery_days = max(c["delivery_days"] for _, c in picks)
    reason = "\n".join(f"{r['title']}: {c['reason']}" for r, c in picks)
    alternatives = "\n".join(f"{r['title']} - {a.get('supplier')}: {a.get('why_not')}"
                             for r, c in picks for a in c.get("alternatives", []))
    return {
        "purchase_orderno": str(po_number),
        "supplier": supplier,
        "order_date": SIMULATION_DATE.isoformat(),
        "delivery_date": (SIMULATION_DATE + timedelta(days=delivery_days)).isoformat(),
        "total_amount": round(sum(l["linetotal"] for l in lines), 2),
        "reason": reason,
        "alternatives": alternatives,
        "escalated": any(c.get("escalate") for _, c in picks),
        "lines": lines,
    }


if __name__ == "__main__":
    send = "--send" in sys.argv
    data = get_data()
    open_isbns = open_order_isbns(data["po_lines"], data["receipts"], data["purchaseorder"])
    results = check_stock(data["books"], data["sales"], open_isbns, data["price_list"])
    po_number = next_po_number(data["po_lines"], data["purchaseorder"])
    scores = supplier_scores(data["purchaseorder"], data["receipts"], data["Registration"])

    # 1. Betsy chooses a supplier for every title that needs reordering
    per_supplier = {}
    for r in results:
        if not r["needs_reorder"]:
            continue
        options = supplier_options(data["price_list"], r["isbn"], r["days_left"])
        feedback = manager_feedback(data["purchaseorder"], data["po_lines"], r["isbn"])
        choice = choose_supplier(r, options, scores, feedback)
        if not choice["supplier"]:
            print(f"\n{r['title']}: no valid choice, needs the manager. {choice['reason']}")
            continue
        if feedback:
            print(f"\n{r['title']}: following the manager's note: {feedback}")
        per_supplier.setdefault(choice["supplier"], []).append((r, choice))

    # 2. One PO per supplier, with all titles for that supplier as lines
    for supplier, picks in per_supplier.items():
        po = build_po(po_number, supplier, picks)
        print(f"\nPO {po['purchase_orderno']}  {supplier}  EUR {po['total_amount']:.2f}  "
              f"delivery {po['delivery_date']}{'  ESCALATED' if po['escalated'] else ''}")
        for line in po["lines"]:
            print(f"  {line['description']}: {line['quantity']} x EUR {line['unit_price']:.2f}"
                  f" = EUR {line['linetotal']:.2f}")
        print("  Reason:\n    " + po["reason"].replace("\n", "\n    "))
        if send:
            create_po(po)
            print("  Saved as draft in SharePoint.")
        po_number += 1

    if not send:
        print("\nDry run: nothing saved. Run with --send to save the drafts.")