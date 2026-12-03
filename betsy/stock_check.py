"""Betsy's stock check: how many days of stock each title has left.

days left = stock / average daily sales.
A title needs reordering when it runs out before a delivery could arrive.
"""
from datetime import date, datetime, timedelta

from gateway import get_data

SIMULATION_DATE = date(2026, 11, 27)   # "today" in the simulation
SALES_WINDOW_DAYS = 14                 # average sales over the last 14 days
LEAD_TIME_DAYS = 3                     # placeholder until price lists are loaded
SAFETY_BUFFER_DAYS = 2                 # extra days in case a delivery is late


from zoneinfo import ZoneInfo

def to_local_date(utc_string):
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


def check_stock(books, sales, today=SIMULATION_DATE):
    """Return one result per title: stock, sales speed, days left, reorder yes/no."""
    reorder_point = LEAD_TIME_DAYS + SAFETY_BUFFER_DAYS
    results = []
    for book in books:
        avg = average_daily_sales(sales, book["isbn"], today)
        stock = book["stock_qty"]
        days_left = stock / avg if avg > 0 else None   # None = no recent sales
        results.append({
            "title": book.get("title", book.get("Title")),
            "isbn": book["isbn"],
            "stock": stock,
            "avg_daily_sales": round(avg, 2),
            "days_left": round(days_left, 1) if days_left is not None else None,
            "needs_reorder": days_left is not None and days_left <= reorder_point,
        })
    return results


if __name__ == "__main__":
    books, sales = get_data()
    results = check_stock(books, sales)
    results.sort(key=lambda r: r["days_left"] if r["days_left"] is not None else 999)

    print(f"Stock check for {SIMULATION_DATE} (reorder when days left <= "
          f"{LEAD_TIME_DAYS + SAFETY_BUFFER_DAYS})\n")
    for r in results:
        days = r["days_left"] if r["days_left"] is not None else "no sales"
        flag = "REORDER" if r["needs_reorder"] else ""
        print(f"{r['title'][:35]:<36} stock {r['stock']:>4.0f}  "
              f"sells {r['avg_daily_sales']:>4}/day  days left {days!s:>8}  {flag}")