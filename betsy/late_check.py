"""Betsy's late-delivery check (SOLL 1: open-order follow-up).

1. Find sent purchase orders past their delivery date without a goods receipt.
2. Check the stock left for the titles on that order.
3. Enough stock to wait  -> Betsy waits quietly (no alert).
   Stock runs out soon   -> Betsy alerts the manager with a reason and suggests
                            the next best supplier (the manager decides: wait or switch).
4. Betsy alerts only once per late order while the message is still "new".

"Runs out soon" = stock lasts no longer than the fastest other supplier needs + buffer,
so there is still time to order elsewhere if the manager decides to.

Usage:  python betsy/late_check.py                       (dry run, simulation date)
        python betsy/late_check.py 2026-12-02            (dry run, another day)
        python betsy/late_check.py 2026-12-02 --send     (save alerts in betsy_messages)
"""
import sys
from datetime import date

from gateway import create_message, get_data
from llm import ask
from stock_check import (SAFETY_BUFFER_DAYS, SIMULATION_DATE, check_stock,
                         delivery_days_per_supplier, open_order_isbns, to_local_date)
from supplier_choice import choose_supplier
from supplier_options import supplier_options
from supplier_score import supplier_scores

ALERT_PROMPT ="""A delivery is late and stock is running low. Write a short alert for the manager (max 4 sentences).
First ask the manager to check whether the books may have arrived without the goods receipt being registered.
Then say how long the stock will last, which other supplier you suggest and why,
and that if the order has not arrived, the manager can wait or cancel and order from the suggested supplier.
Plain text only, no markdown."""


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
                          "can_wait": can_wait, "stock_result": result})
    return situation


def suggest_alternative(order, line, price_list, today, scores=None):
    """Next best supplier for one title, leaving out the supplier that is late."""
    options = [o for o in supplier_options(price_list, line["isbn"], line["days_left"], today)
               if o["supplier"] != order["supplier"]]
    if not options or not line["stock_result"]:
        return None
    choice = choose_supplier(line["stock_result"], options, scores)
    return choice if choice.get("supplier") else None


def write_alert(order, situation, suggestions):
    """Let the LLM write the alert for the manager (business data only)."""
    facts = (f"PO {order['purchase_orderno']} from {order['supplier']}, "
             f"due {order['delivery_date'].strftime('%d/%m/%Y')}, {order['days_late']} day(s) late.\n")
    for s in situation:
        facts += (f"{s['title']}: {s['quantity']} copies ordered, stock lasts {s['days_left']} more days.\n")
        suggestion = suggestions.get(s["isbn"])
        if suggestion:
            facts += (f"Suggested supplier: {suggestion['supplier']}, EUR {suggestion['price_cents'] / 100:.2f} "
                      f"per copy, {suggestion['delivery_days']} day(s) delivery. Why: {suggestion['reason']}\n")
    return ask(ALERT_PROMPT, facts)


if __name__ == "__main__":
    send = "--send" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--send"]
    today = date.fromisoformat(args[0]) if args else SIMULATION_DATE
    data = get_data()
    open_isbns = open_order_isbns(data["po_lines"], data["receipts"], data["purchaseorder"])
    stock_results = check_stock(data["books"], data["sales"], open_isbns, data["price_list"], today)
    late = late_orders(data["purchaseorder"], data["po_lines"], data["receipts"], today)
    scores = supplier_scores(data["purchaseorder"], data["receipts"], data["Registration"])

    # open (unread) late-delivery alerts: PO number -> title of that alert
    open_alerts = {m.get("purchase_orderno"): m.get("Title", "") for m in data["betsy_messages"]
                   if (m.get("type") or {}).get("Value") == "late delivery"
                   and (m.get("status") or {}).get("Value") == "new"}

    print(f"Late-delivery check for {today}: {len(late)} late order(s)")
    for order in late:
        po_no = order["purchase_orderno"]
        situation = stock_situation(order, stock_results, data["price_list"], today)
        # critical = stock runs out before even the fastest other supplier could deliver
        critical = any(s["days_left"] is not None and s["days_left"] <= s["fastest_other_delivery"]
                       for s in situation)

        print(f"\nPO {po_no} from {order['supplier']} is "
              f"{order['days_late']} day(s) late (due {order['delivery_date']})")
        for s in situation:
            print(f"  {s['title']}: stock lasts {s['days_left']} days "
                  f"({'can wait' if s['can_wait'] else 'running out'})")

        if all(s["can_wait"] for s in situation):
            print("  -> Enough stock: Betsy waits, no alert.")
            continue
        if po_no in open_alerts:
            if not critical or open_alerts[po_no].startswith("URGENT"):
                print("  -> Already alerted, still waiting for the manager.")
                continue
            print("  -> Alert still unread and stock is now critical: sending an URGENT reminder.")

        suggestions = {}
        for s in situation:
            if not s["can_wait"]:
                suggestion = suggest_alternative(order, s, data["price_list"], today, scores)
                if suggestion:
                    suggestions[s["isbn"]] = suggestion
                    print(f"  Suggested: {suggestion['supplier']} "
                          f"(EUR {suggestion['price_cents'] / 100:.2f}, {suggestion['delivery_days']} days)")

        alert = write_alert(order, situation, suggestions)
        if not alert:   # AI unavailable: a plain alert built from the facts
            alert = (f"PO {po_no} from {order['supplier']} is {order['days_late']} day(s) late. "
                     + " ".join(f"{s['title']}: stock lasts {s['days_left']} days." for s in situation)
                     + " Please check whether it arrived, wait, or cancel and reorder. (AI unavailable)")
        print("  -> ALERT for the manager:\n  " + alert.replace("\n", "\n  "))
        if send:
            create_message({
                "title": f"{'URGENT: ' if critical else ''}PO {po_no} is {order['days_late']} day(s) late",
                "message": alert,
                "type": "late delivery",
                "purchase_orderno": po_no,
            })
            print("  Saved in betsy_messages.")

    if not send:
        print("\nDry run: nothing saved. Add --send to save the alerts.")