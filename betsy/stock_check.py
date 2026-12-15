"""Betsy's stock check: how many days of stock each title has left.

days left = stock / average daily sales.
A title needs reordering when it runs out before a delivery could arrive,
unless it is already on an open order (a purchase order without a goods receipt).

Reorder point = slowest supplier's delivery days + buffer, so slower (cheaper) suppliers stay an option.
Urgent = stock runs out before even the fastest supplier could deliver.
"""
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from gateway import get_data

START_DATE = date(2026, 11, 27)        # first day of the simulation
STATE_FILE = "sim_state.json"          # simulation date, shared by all of Betsy's scripts


def load_state():
    """The simulation state; starts on START_DATE if there is no state file yet."""
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except FileNotFoundError:
        return {"today": START_DATE.isoformat(), "booked_lines": [], "arrivals": {}, "delivered": []}


SIMULATION_DATE = date.fromisoformat(load_state()["today"])      # "today" in the simulation
SALES_WINDOW_DAYS = 14                 # average sales over the last 14 days
SAFETY_BUFFER_DAYS = 2                 # extra days in case a delivery is late


def to_local_date(utc_string):
    """SharePoint sends dates in UTC; convert them to the Dutch calendar date."""
    moment = datetime.fromisoformat(utc_string.replace("Z", "+00:00"))
    return moment.astimezone(ZoneInfo("Europe/Amsterdam")).date()


def average_daily_sales(sales, isbn, today):
    """Average copies sold per day for one title over the sales window."""
    start = today - timedelta(days=SALES_WINDOW_DAYS - 1)
    total = sum(
        sale["quantity"]
        for sale in sales
        if sale["isbn"] == isbn and start <= to_local_date(sale["sale_date"]) <= today
    )
    return total / SALES_WINDOW_DAYS


def open_order_isbns(po_lines, receipts, purchase_orders=None):
    """ISBNs on a purchase order without a goods receipt yet (books still on their way).

    Rejected and cancelled purchase orders don't count: those books are not coming.
    """
    received_pos = {r["purchase_orderno"] for r in receipts}
    closed_pos = set()
    if purchase_orders:
        closed_pos = {po["purchase_orderno"] for po in purchase_orders
                      if (po.get("status") or {}).get("Value") in ("rejected", "cancelled")}
    return {line["item_code"] for line in po_lines
            if line["purchase_orderno"] not in received_pos
            and line["purchase_orderno"] not in closed_pos}

def delivery_days_per_supplier(price_list, isbn, today):
    """Delivery days per supplier for one title, from each supplier's latest price list."""
    latest = {}
    for row in price_list:
        if row["field_2"] != isbn:
            continue
        valid_from = to_local_date(row["field_5"])
        if valid_from > today:
            continue
        supplier = row["field_1"]
        if supplier not in latest or valid_from > latest[supplier][0]:
            latest[supplier] = (valid_from, int(row["field_4"]))
    return {supplier: days for supplier, (_, days) in latest.items()}


def check_stock(books, sales, open_isbns, price_list, today=SIMULATION_DATE):
    """Return one result per title: stock, sales speed, days left, reorder yes/no, urgent yes/no."""
    results = []
    for book in books:
        avg = average_daily_sales(sales, book["isbn"], today)
        stock = book["stock_qty"]
        days_left = stock / avg if avg > 0 else None   # None = no recent sales
        on_order = book["isbn"] in open_isbns
        delivery = delivery_days_per_supplier(price_list, book["isbn"], today)
        slowest = max(delivery.values(), default=0)
        fastest = min(delivery.values(), default=0)
        reorder_point = slowest + SAFETY_BUFFER_DAYS
        needs_reorder = days_left is not None and days_left <= reorder_point and not on_order
        results.append({
            "title": book.get("title", book.get("Title")),
            "isbn": book["isbn"],
            "stock": stock,
            "avg_daily_sales": round(avg, 2),
            "days_left": round(days_left, 1) if days_left is not None else None,
            "reorder_point": reorder_point,
            "on_order": on_order,
            "needs_reorder": needs_reorder,
            "urgent": needs_reorder and days_left < fastest,
        })
    return results


if __name__ == "__main__":
    data = get_data()
    open_isbns = open_order_isbns(data["po_lines"], data["receipts"])
    results = check_stock(data["books"], data["sales"], open_isbns, data["price_list"])
    results.sort(key=lambda r: r["days_left"] if r["days_left"] is not None else 999)

    print(f"Stock check for {SIMULATION_DATE}\n")
    for r in results:
        days = r["days_left"] if r["days_left"] is not None else "no sales"
        flag = ("URGENT" if r["urgent"] else "REORDER" if r["needs_reorder"]
                else "ON ORDER" if r["on_order"] else "")
        print(f"{r['title'][:35]:<36} stock {r['stock']:>4.0f}  "
              f"sells {r['avg_daily_sales']:>4}/day  days left {days!s:>8}  "
              f"reorder at {r['reorder_point']:>2}  {flag}")