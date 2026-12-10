"""Betsy's supplier options: the facts per supplier for each title that needs reordering.

For every supplier on the price list: latest price, delivery days, whether the books
arrive before stock runs out, and how the price moved compared to earlier weeks.
Betsy (the LLM) uses these facts later to choose a supplier and explain why.
"""
from gateway import get_data
from stock_check import SIMULATION_DATE, check_stock, open_order_isbns, to_local_date


def supplier_options(price_list, isbn, days_left, today=SIMULATION_DATE):
    """One option per supplier for this title, cheapest first."""
    per_supplier = {}
    for row in price_list:
        if row["field_2"] != isbn:
            continue
        valid_from = to_local_date(row["field_5"])
        if valid_from <= today:
            per_supplier.setdefault(row["field_1"], []).append((valid_from, row))

    options = []
    for supplier, rows in per_supplier.items():
        rows.sort(key=lambda pair: pair[0])               # oldest price list first
        latest = rows[-1][1]
        price_cents = int(latest["field_3"])
        earlier = [int(r["field_3"]) for _, r in rows[:-1]]
        change = None
        if earlier:
            average_before = sum(earlier) / len(earlier)
            change = round((price_cents - average_before) / average_before * 100, 1)
        delivery_days = int(latest["field_4"])
        options.append({
            "supplier": supplier,
            "price_cents": price_cents,
            "delivery_days": delivery_days,
            "arrives_in_time": days_left is not None and delivery_days <= days_left,
            "price_change_pct": change,                     # vs average of earlier weeks
        })
    return sorted(options, key=lambda o: o["price_cents"])


if __name__ == "__main__":
    data = get_data()
    open_isbns = open_order_isbns(data["po_lines"], data["receipts"])
    results = check_stock(data["books"], data["sales"], open_isbns, data["price_list"])

    for r in results:
        if not r["needs_reorder"]:
            continue
        label = "URGENT" if r["urgent"] else "REORDER"
        print(f"\n{r['title']} ({label}, {r['days_left']} days left)")
        for o in supplier_options(data["price_list"], r["isbn"], r["days_left"]):
            change = f"{o['price_change_pct']:+.1f}%" if o["price_change_pct"] is not None else "new"
            in_time = "in time" if o["arrives_in_time"] else "too late"
            print(f"  {o['supplier']:<28} EUR {o['price_cents'] / 100:>6.2f}  "
                  f"{o['delivery_days']} days ({in_time})  price {change}")