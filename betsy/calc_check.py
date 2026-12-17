"""
Shows Betsy's stock calculation step by step for one title (evidence for FR1).

Usage:
    python betsy/calc_check.py "The Housemaid"
"""
import sys
from datetime import timedelta

from gateway import get_data
from stock_check import SIMULATION_DATE, to_local_date

WINDOW_DAYS = 14
BUFFER_DAYS = 2


def pick(row, *names):
    for n in names:
        if n in row and row[n] not in (None, ""):
            return row[n]
    return None


def as_date(value):
    d = to_local_date(value)
    return d.date() if hasattr(d, "date") else d


title = sys.argv[1] if len(sys.argv) > 1 else "The Housemaid"
data = get_data()
today = SIMULATION_DATE

book = next(b for b in data["books"] if (b.get("title") or b.get("Title")) == title)
isbn = pick(book, "isbn", "ISBN", "item_code")
stock = float(pick(book, "stock", "Stock") or 0)

start = today - timedelta(days=WINDOW_DAYS)
sold = 0
for s in data["sales"]:
    if pick(s, "isbn", "item_code", "ISBN") != isbn:
        continue
    day = as_date(pick(s, "sale_date", "sold_at", "date", "Created"))
    if start < day <= today:
        sold += float(pick(s, "quantity", "qty", "Quantity") or 0)
avg = sold / WINDOW_DAYS
days_left = stock / avg if avg else float("inf")

delivery = {}
for p in data["price_list"]:
    if pick(p, "isbn", "field_2") == isbn:
        supplier = pick(p, "supplier", "field_1")
        delivery[supplier] = int(float(pick(p, "delivery_days", "field_4")))
slowest = max(delivery.values())
fastest = min(delivery.values())
reorder_point = slowest + BUFFER_DAYS

print(f"Stock check for '{title}' (ISBN {isbn}) on {today}")
print(f"1. Sold in the last {WINDOW_DAYS} days: {sold:.0f} copies")
print(f"2. Average daily sales: {sold:.0f} / {WINDOW_DAYS} = {avg:.2f} per day")
print(f"3. Stock: {stock:.0f}  ->  days of stock left: {stock:.0f} / {avg:.2f} = {days_left:.1f} days")
print(f"4. Delivery days per supplier: {delivery}")
print(f"5. Reorder point: slowest {slowest} + buffer {BUFFER_DAYS} = {reorder_point} days")
print(f"   Needs reorder? {days_left:.1f} < {reorder_point} -> {'YES' if days_left < reorder_point else 'NO'}")
print(f"   Urgent (no supplier in time)? {days_left:.1f} < fastest {fastest} -> {'YES' if days_left < fastest else 'NO'}")