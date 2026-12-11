"""Betsy's late-delivery check (SOLL 1: open-order follow-up).

1. Find sent purchase orders past their delivery date without a goods receipt.
2. Check the stock left for the titles on that order.
3. Enough stock to wait  -> Betsy waits quietly (no alert).
   Stock runs out soon   -> Betsy alerts the manager with a reason.

"Runs out soon" = stock lasts no longer than the fastest other supplier needs + buffer,
so there is still time to order elsewhere if the manager decides to.

Usage:  python betsy/late_check.py              (uses the simulation date)
        python betsy/late_check.py 2026-12-02   (pretend it is another day)
"""
import sys
from datetime import date

from gateway import get_data
from llm import ask
from stock_check import (SAFETY_BUFFER_DAYS, SIMULATION_DATE, check_stock,
                         delivery_days_per_supplier, open_order_isbns, to_local_date)

ALERT_PROMPT = """You are Betsy, the purchasing assistant of Readers Haven, a small online bookstore.
A delivery is late and stock is running low. Write a short alert for the manager (max 3 sentences):
what is late, how long the stock will last, and what the options are
(wait for the order, cancel and order elsewhere). Be factual. Write the alert text only."""


def late_orders(purchase_orders, po_lines, receipts, today):
    """Sent purchase orders whose delivery date has passed and that have no goods receipt yet."""
    received = {r["purchase_orderno"] for r in receipts}
    late = []
    for po in purchase_orders:
        status = (po.get("status") or {}).get("Value")
        if status != "sent" or po["purchase_orderno"] in received or not po.get("delivery_date"):
            continue
        due = to_local_date(po["delivery_date"])
        if due < today:
            lines = [l for l in po_lines if l["purchase_orderno"] == po["purchase_orderno"]]
            late.append({
                "purchase_orderno": po["purchase_orderno"],
                "supplier": po["supplier"],
                "delivery_date": due,
                "days_late": (today - due).days,
                "lines": [{"isbn": l["item_code"], "title": l["description"],
                           "quantity": int(l["quantity"])} for l in lines],
            })
    return late


def stock_situation(order, stock_results, price_list, today):
    """Per title on the order: days of stock left and whether we can still wait."""
    by_isbn = {r["isbn"]: r for r in stock_results}
    situation = []
    for line in order["lines"]:
        result = by_isbn.get(line["isbn"])
        days_left = result["days_left"] if result else None
        delivery = delivery_days_per_supplier(price_list, line["isbn"], today)
        fastest = min(delivery.values(), default=0)
        can_wait = days_left is None or days_left > fastest + SAFETY_BUFFER_DAYS
        situation.append({**line, "days_left": days_left, "fastest_other_delivery": fastest,
                          "can_wait": can_wait})
    return situation


def write_alert(order, situation):
    """Let the LLM write the alert for the manager (business data only)."""
    facts = (f"PO {order['purchase_orderno']} from {order['supplier']}, "
             f"due {order['delivery_date'].strftime('%d/%m/%Y')}, {order['days_late']} day(s) late.\n"
             + "\n".join(f"{s['title']}: {s['quantity']} copies ordered, stock lasts "
                         f"{s['days_left']} more days, fastest other supplier delivers in "
                         f"{s['fastest_other_delivery']} day(s)" for s in situation))
    return ask(ALERT_PROMPT, facts)


if __name__ == "__main__":
    today = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else SIMULATION_DATE
    data = get_data()
    open_isbns = open_order_isbns(data["po_lines"], data["receipts"])
    stock_results = check_stock(data["books"], data["sales"], open_isbns, data["price_list"], today)
    late = late_orders(data["purchaseorder"], data["po_lines"], data["receipts"], today)

    print(f"Late-delivery check for {today}: {len(late)} late order(s)")
    for order in late:
        situation = stock_situation(order, stock_results, data["price_list"], today)
        print(f"\nPO {order['purchase_orderno']} from {order['supplier']} is "
              f"{order['days_late']} day(s) late (due {order['delivery_date']})")
        for s in situation:
            print(f"  {s['title']}: stock lasts {s['days_left']} days "
                  f"({'can wait' if s['can_wait'] else 'running out'})")
        if all(s["can_wait"] for s in situation):
            print("  -> Enough stock: Betsy waits, no alert.")
        else:
            print("  -> ALERT for the manager:")
            print("  " + write_alert(order, situation).replace("\n", "\n  "))