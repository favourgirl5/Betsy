"""Webshop simulator: plays the Readers Haven webshop, one part of the day at a time.

A day has three parts (morning, midday, afternoon), matching Betsy's three daily runs.

    python betsy/webshop.py next       play the next part of the day (after the afternoon: next day)
    python betsy/webshop.py next-day   play all remaining parts of the day at once
    python betsy/webshop.py book       only book newly uploaded goods receipts into stock
    python betsy/webshop.py status     show the simulation date and part of the day

Each part: new goods receipts are booked into stock, customers buy books (sales + stock go to
SharePoint), and on Monday mornings the suppliers send new price lists.
The simulation date is kept in sim_state.json; all of Betsy's scripts use it as "today".
"""
import json
import math
import random
import sys
from datetime import date, timedelta

from gateway import get_data, webshop
from stock_check import STATE_FILE, average_daily_sales, load_state, to_local_date

PROFILES_FILE = "test_data/supplier_profiles.json"
PARTS = ["morning", "midday", "afternoon"]
SHARE = [0.0, 0.3, 0.7, 1.0]            # cumulative share of the day's sales after each part


def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def book_receipts(data, state, stock):
    """Add the quantity of every goods receipt line not booked before to the stock."""
    booked = set(state["booked_lines"])
    changed = set()
    for line in data["OrderReceiptLines"]:
        if line["ID"] in booked:
            continue
        booked.add(line["ID"])
        isbn = line.get("item_code")
        if isbn in stock:
            stock[isbn]["stock_qty"] += int(line.get("quantity") or 0)
            changed.add(isbn)
            print(f"  Booked receipt {line.get('receipt_no')}: +{int(line['quantity'])} {stock[isbn]['title']}")
    state["booked_lines"] = sorted(booked)
    return changed


def customer_sales(data, stock, today, part):
    """Customers buy books in this part of the day.

    The whole day's demand is drawn once per day (same every time for that date),
    then split over the three parts: 30% morning, 40% midday, 30% afternoon.
    """
    rng = random.Random(today.toordinal())
    sales, changed, stockouts = [], set(), []
    for isbn, book in stock.items():
        speed = average_daily_sales(data["sales"], isbn, today - timedelta(days=1))
        day_wanted = max(0, round(rng.gauss(speed, math.sqrt(speed)))) if speed > 0 else 0
        wanted = round(day_wanted * SHARE[part + 1]) - round(day_wanted * SHARE[part])
        sold = min(wanted, int(book["stock_qty"]))
        if wanted > sold:
            stockouts.append(f"{book['title']} (wanted {wanted}, had {int(book['stock_qty'])})")
        if sold:
            book["stock_qty"] -= sold
            changed.add(isbn)
            sales.append({"isbn": isbn, "sale_date": today.isoformat(), "quantity": sold})
    return sales, changed, stockouts


def weekly_price_lists(data, profiles, today):
    """Every Monday each supplier sends a new price list (behaviour from its hidden profile)."""
    if today.weekday() != 0:
        return []
    if any(to_local_date(r["field_5"]) == today for r in data["price_list"]):
        return []                                   # this week's lists are already there
    latest = {}
    for r in data["price_list"]:
        key = (r["field_1"], r["field_2"])
        d = to_local_date(r["field_5"])
        if key not in latest or d > latest[key][0]:
            latest[key] = (d, int(r["field_3"]))
    prices = []
    for (supplier, isbn), (_, last_cents) in latest.items():
        profile = profiles.get(supplier)
        if not profile:
            continue
        rng = random.Random(f"{today}{supplier}{isbn}")
        vol = profile["price_volatility"]           # how much this supplier's prices jump
        new_cents = round(last_cents * (1 + rng.uniform(-vol, vol)))
        prices.append({"supplier": supplier, "isbn": isbn, "price_cents": new_cents,
                       "delivery_days": profile["delivery_days"], "valid_from": today.isoformat()})
    return prices


def stock_updates(stock, changed):
    return [{"id": stock[i]["ID"], "stock_qty": int(stock[i]["stock_qty"])} for i in changed]


def play_part(state, profiles):
    """Play the next part of the day and send everything to SharePoint."""
    if state.get("parts_done", len(PARTS)) >= len(PARTS):   # day finished -> start the next day
        state["today"] = (date.fromisoformat(state["today"]) + timedelta(days=1)).isoformat()
        state["parts_done"] = 0
    today, part = date.fromisoformat(state["today"]), state["parts_done"]
    print(f"=== Webshop {today} {PARTS[part]} ===")

    data = get_data()
    stock = {b["isbn"]: {**b, "title": b.get("title", b.get("Title"))} for b in data["books"]}
    changed = book_receipts(data, state, stock)
    sales, sold_titles, stockouts = customer_sales(data, stock, today, part)
    changed |= sold_titles
    prices = weekly_price_lists(data, profiles, today) if part == 0 else []

    webshop({"sales": sales, "stock": stock_updates(stock, changed), "prices": prices})
    if prices:
        print(f"  Monday: {len(prices)} new supplier prices received")
    print(f"  {sum(s['quantity'] for s in sales)} books sold across {len(sales)} titles")
    for s in stockouts:
        print(f"  OUT OF STOCK: {s}")
    state.setdefault("stockouts", []).extend(f"{today} {PARTS[part]} {s}" for s in stockouts)

    state["parts_done"] = part + 1
    save_state(state)


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "status"
    state = load_state()

    if command == "status":
        done = state.get("parts_done", len(PARTS))
        print(f"Simulation date: {state['today']}  ({done}/{len(PARTS)} parts of the day played)")

    elif command == "book":
        data = get_data()
        stock = {b["isbn"]: {**b, "title": b.get("title", b.get("Title"))} for b in data["books"]}
        changed = book_receipts(data, state, stock)
        if changed:
            webshop({"sales": [], "stock": stock_updates(stock, changed)})
        save_state(state)
        print(f"Booked {len(changed)} title(s) into stock.")

    elif command in ("next", "next-day"):
        with open(PROFILES_FILE) as f:
            profiles = json.load(f)
        play_part(state, profiles)
        while command == "next-day" and state["parts_done"] < len(PARTS):
            play_part(state, profiles)

    else:
        sys.exit(__doc__)