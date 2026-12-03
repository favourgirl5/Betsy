"""Betsy's stock check: how many days of stock each title has left.

days left = stock / average daily sales.
A title needs reordering when it runs out before a delivery could arrive,
unless it is already on an open order (a purchase order without a goods receipt).
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from gateway import get_data

SIMULATION_DATE = date(2026, 11, 27)   # "today" in the simulation
SALES_WINDOW_DAYS = 14                 # average sales over the last 14 days
LEAD_TIME_DAYS = 3                     # placeholder until price lists are loaded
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


def open_order_isbns(po_lines, receipts):
    """ISBNs on a purchase order without a goods receipt yet (books still on their way)."""
    received_pos = {r["purchase_orderno"] for r in receipts}
    return {line["item_code"] for line in po_lines if line["purchase_orderno"] not in received_pos}


def check_stock(books, sales, open_isbns, today=SIMULATION_DATE):
    """Return one result per title: stock, sales speed, days left, on order, reorder yes/no."""
    reorder_point = LEAD_TIME_DAYS + SAFETY_BUFFER_DAYS
    results = []
    for book in books:
        avg = average_daily_sales(sales, book["isbn"], today)
        stock = book["stock_qty"]
        days_left = stock / avg if avg > 0 else None   # None = no recent sales
        on_order = book["isbn"] in open_isbns
        results.append({
            "title": book.get("title", book.get("Title")),
            "isbn": book["isbn"],
            "stock": stock,
            "avg_daily_sales": round(avg, 2),
            "days_left": round(days_left, 1) if days_left is not None else None,
            "on_order": on_order,
            "needs_reorder": days_left is not None and days_left <= reorder_point and not on_order,
        })
    return results


if __name__ == "__main__":
    data = get_data()
    open_isbns = open_order_isbns(data["po_lines"], data["receipts"])
    results = check_stock(data["books"], data["sales"], open_isbns)
    results.sort(key=lambda r: r["days_left"] if r["days_left"] is not None else 999)

    print(f"Stock check for {SIMULATION_DATE} (reorder when days left <= "
          f"{LEAD_TIME_DAYS + SAFETY_BUFFER_DAYS})\n")
    for r in results:
        days = r["days_left"] if r["days_left"] is not None else "no sales"
        flag = "REORDER" if r["needs_reorder"] else ("ON ORDER" if r["on_order"] else "")
        print(f"{r['title'][:35]:<36} stock {r['stock']:>4.0f}  "
              f"sells {r['avg_daily_sales']:>4}/day  days left {days!s:>8}  {flag}")