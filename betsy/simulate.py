"""Simulator: fast-forward Readers Haven day by day to test Betsy.

Every simulated day:
  1. deliveries that arrive today are added to stock (suppliers behave as their hidden profile says)
  2. customers buy books (based on each title's recent sales speed, with some randomness)
  3. Betsy does her daily stock check and orders what is needed (orders are auto-approved here)

Two modes, run with the same random demand so they can be compared fairly:
  --mode rule   simple rule: cheapest supplier that arrives in time, otherwise the fastest (no AI)
  --mode ai     the real Betsy: the LLM chooses, using supplier reliability seen so far

Everything happens in memory: nothing is written to SharePoint.
The hidden supplier profiles are only used here, never shown to Betsy.

Usage:  python betsy/simulate.py --mode rule --days 30
        python betsy/simulate.py --mode ai --days 30
"""
import argparse
import copy
import json
import math
import random
from datetime import timedelta

from draft_po import TARGET_STOCK
from gateway import get_data
from stock_check import SIMULATION_DATE, average_daily_sales, check_stock
from supplier_choice import choose_supplier
from supplier_options import supplier_options

PROFILES_FILE = "test_data/supplier_profiles.json"
PRICE_JUMP_PCT = 10


def daily_demand(isbn_speeds, days, seed):
    """Random customer demand per day and title, generated up front so both modes get the same days."""
    rng = random.Random(seed)
    demand = []
    for _ in range(days):
        day = {}
        for isbn, speed in isbn_speeds.items():
            qty = rng.gauss(speed, math.sqrt(speed)) if speed > 0 else 0
            day[isbn] = max(0, round(qty))
        demand.append(day)
    return demand


def rule_choice(result, options):
    """Stand-in for the AI: cheapest that arrives in time, otherwise the fastest."""
    in_time = [o for o in options if o["arrives_in_time"]]
    chosen = min(in_time, key=lambda o: o["price_cents"]) if in_time else \
        min(options, key=lambda o: (o["delivery_days"], o["price_cents"]))
    jump = (chosen["price_change_pct"] or 0) > PRICE_JUMP_PCT
    return {"supplier": chosen["supplier"], "price_cents": chosen["price_cents"],
            "delivery_days": chosen["delivery_days"],
            "escalate": not in_time or jump, "reason": "rule"}


def sim_scores(deliveries):
    """Reliability seen so far in the simulation (on-time rate), in the format score_for() expects."""
    per = {}
    for d in deliveries:
        p = per.setdefault(d["supplier"], [0, 0])
        p[0] += d["on_time"]
        p[1] += 1
    return {s: {"score": round(ok / n, 2)} for s, (ok, n) in per.items()}


def simulate(data, profiles, mode, days, seed):
    rng = random.Random(seed + 1)                     # supplier behaviour, same in both modes
    books = copy.deepcopy(data["books"])
    sales = list(data["sales"])
    price_list = data["price_list"]
    titles = {b["isbn"]: b.get("title", b.get("Title")) for b in books}

    speeds = {b["isbn"]: average_daily_sales(sales, b["isbn"], SIMULATION_DATE) for b in books}
    demand = daily_demand(speeds, days, seed)

    open_orders, deliveries, log = [], [], []
    stats = {"orders": 0, "escalations": 0, "spend_cents": 0, "late": 0,
             "stockout_days": 0, "lost_sales": 0, "ai_calls": 0}
    stockout_titles = {}

    for day_index in range(days):
        today = SIMULATION_DATE + timedelta(days=day_index + 1)
        stock = {b["isbn"]: b for b in books}

        # 1. deliveries arriving today
        for order in [o for o in open_orders if o["arrival"] <= today]:
            stock[order["isbn"]]["stock_qty"] += order["qty"]
            on_time = order["arrival"] <= order["promised"]
            stats["late"] += not on_time
            deliveries.append({"supplier": order["supplier"], "on_time": on_time})
            log.append(f"{today}  delivered  {titles[order['isbn']][:28]:<28} {order['qty']:>3} from "
                       f"{order['supplier']}{'' if on_time else '  (LATE)'}")
            open_orders.remove(order)

        # 2. customers buy books
        for isbn, wanted in demand[day_index].items():
            book = stock[isbn]
            sold = min(wanted, int(book["stock_qty"]))
            if wanted > sold:
                stats["stockout_days"] += 1
                stats["lost_sales"] += wanted - sold
                stockout_titles[titles[isbn]] = stockout_titles.get(titles[isbn], 0) + 1
            book["stock_qty"] -= sold
            sales.append({"isbn": isbn, "sale_date": f"{today.isoformat()}T12:00:00Z", "quantity": sold})

        # 3. Betsy's daily check
        open_isbns = {o["isbn"] for o in open_orders}
        for r in check_stock(books, sales, open_isbns, price_list, today):
            if not r["needs_reorder"]:
                continue
            options = supplier_options(price_list, r["isbn"], r["days_left"], today)
            if mode == "ai":
                stats["ai_calls"] += 1
                choice = choose_supplier(r, options, sim_scores(deliveries))
                if not choice.get("supplier"):
                    stats["escalations"] += 1
                    log.append(f"{today}  NO CHOICE  {r['title'][:28]}: {choice.get('reason')}")
                    continue
            else:
                choice = rule_choice(r, options)

            profile = profiles[choice["supplier"]]
            promised = today + timedelta(days=choice["delivery_days"])
            late_days = 0 if rng.random() < profile["on_time_rate"] else rng.randint(1, 3)
            qty = max(TARGET_STOCK - int(r["stock"]), 1)
            open_orders.append({"isbn": r["isbn"], "supplier": choice["supplier"], "qty": qty,
                                "promised": promised, "arrival": promised + timedelta(days=late_days)})
            stats["orders"] += 1
            stats["spend_cents"] += qty * choice["price_cents"]
            stats["escalations"] += bool(choice.get("escalate"))
            log.append(f"{today}  ORDER      {r['title'][:28]:<28} {qty:>3} from {choice['supplier']} "
                       f"(EUR {choice['price_cents'] / 100:.2f}, {choice['delivery_days']}d)"
                       f"{'  ESCALATED' if choice.get('escalate') else ''}")

    stats["stockout_titles"] = stockout_titles
    stats["deliveries"] = len(deliveries)
    return stats, log


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["rule", "ai"], default="rule")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--quiet", action="store_true", help="only show the summary")
    args = parser.parse_args()

    with open(PROFILES_FILE) as f:
        profiles = json.load(f)
    stats, log = simulate(get_data(), profiles, args.mode, args.days, args.seed)

    if not args.quiet:
        print("\n".join(log))
    end = SIMULATION_DATE + timedelta(days=args.days)
    print(f"\n=== {args.mode.upper()} mode, {args.days} days ({SIMULATION_DATE} to {end}), seed {args.seed} ===")
    print(f"Orders placed:        {stats['orders']}  (escalated: {stats['escalations']})")
    print(f"Total spend:          EUR {stats['spend_cents'] / 100:,.2f}")
    print(f"Deliveries:           {stats['deliveries']}  (late: {stats['late']})")
    print(f"Stockout days:        {stats['stockout_days']}  (lost sales: {stats['lost_sales']} copies)")
    for title, n in sorted(stats["stockout_titles"].items(), key=lambda kv: -kv[1]):
        print(f"   {title}: {n} day(s) out of stock")
    if args.mode == "ai":
        print(f"AI calls:             {stats['ai_calls']}")

    with open(f"sim_results_{args.mode}.json", "w") as f:
        json.dump({"mode": args.mode, "days": args.days, "seed": args.seed, **stats}, f, indent=2)
    print(f"\nSaved to sim_results_{args.mode}.json")