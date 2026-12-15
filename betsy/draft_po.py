"""Betsy drafts purchase orders: stock check -> supplier choice -> draft PO in SharePoint.

Run without arguments for a dry run (prints the POs only).
Run with --send to save them in SharePoint as drafts for the manager to approve.
Betsy can only draft; nothing goes to a supplier until the manager approves (NFR1).
If the manager rejected an earlier order for a title, Betsy follows the manager's note.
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
    """The manager's note on the most recent rejected PO for this title (or None)."""
    rejected = {po["purchase_orderno"]: po for po in purchase_orders
                if (po.get("status") or {}).get("Value") == "rejected" and po.get("manager_note")}
    notes = [rejected[l["purchase_orderno"]] for l in po_lines
             if l["item_code"] == isbn and l["purchase_orderno"] in rejected]
    if not notes:
        return None
    latest = max(notes, key=lambda po: po.get("Modified", ""))
    return latest["manager_note"]


def order_quantity(result, choice):
    """Default: order up to TARGET_STOCK. The manager's feedback may ask for another amount (1-200)."""
    asked = choice.get("quantity")
    if isinstance(asked, (int, float)) and 1 <= asked <= 200:
        return int(asked)
    return max(TARGET_STOCK - int(result["stock"]), 1)


def build_po(po_number, result, choice):
    """Turn Betsy's choice into the PO the Create PO flow expects."""
    quantity = order_quantity(result, choice)
    unit_price = choice["price_cents"] / 100
    line_total = round(quantity * choice["price_cents"] / 100, 2)
    alternatives = "\n".join(f"{a.get('supplier')}: {a.get('why_not')}"
                             for a in choice.get("alternatives", []))
    return {
        "purchase_orderno": str(po_number),
        "supplier": choice["supplier"],
        "order_date": SIMULATION_DATE.isoformat(),
        "delivery_date": (SIMULATION_DATE + timedelta(days=choice["delivery_days"])).isoformat(),
        "total_amount": line_total,
        "reason": choice["reason"],
        "alternatives": alternatives,
        "escalated": bool(choice.get("escalate")),
        "lines": [{
            "item_code": result["isbn"],
            "description": result["title"],
            "quantity": quantity,
            "unit_price": unit_price,
            "linetotal": line_total,
        }],
    }


if __name__ == "__main__":
    send = "--send" in sys.argv
    data = get_data()
    open_isbns = open_order_isbns(data["po_lines"], data["receipts"], data["purchaseorder"])
    results = check_stock(data["books"], data["sales"], open_isbns, data["price_list"])
    po_number = next_po_number(data["po_lines"], data["purchaseorder"])
    scores = supplier_scores(data["purchaseorder"], data["receipts"], data["Registration"])

    for r in results:
        if not r["needs_reorder"]:
            continue
        options = supplier_options(data["price_list"], r["isbn"], r["days_left"])
        feedback = manager_feedback(data["purchaseorder"], data["po_lines"], r["isbn"])
        choice = choose_supplier(r, options, scores, feedback)
        if not choice["supplier"]:
            print(f"\n{r['title']}: no valid choice, needs the manager. {choice['reason']}")
            continue

        po = build_po(po_number, r, choice)
        line = po["lines"][0]
        print(f"\nPO {po['purchase_orderno']}  {po['supplier']}  {line['description']}  "
              f"{line['quantity']} x EUR {line['unit_price']:.2f} = EUR {po['total_amount']:.2f}  "
              f"delivery {po['delivery_date']}{'  ESCALATED' if po['escalated'] else ''}")
        if feedback:
            print(f"  (Following the manager's note: {feedback})")
        print(f"  Reason: {po['reason']}")
        if send:
            create_po(po)
            print("  Saved as draft in SharePoint.")
        po_number += 1

    if not send:
        print("\nDry run: nothing saved. Run with --send to save the drafts.")