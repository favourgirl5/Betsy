"""Betsy's supplier scores: how reliable each supplier has been so far.

Three parts, equal weight:
  on time   = goods receipt delivery date <= promised PO delivery date
  complete  = invoice not rejected for a quantity mismatch
  invoice   = invoice not rejected for another reason (price mismatch, duplicate, ...)

"""
from datetime import date

from gateway import get_data
from stock_check import to_local_date


NEUTRAL = 0.7


def to_date(value):
    """Dates come either as '2026-11-30' or as a UTC timestamp; return a calendar date."""
    if not value:
        return None
    if "T" in value:
        return to_local_date(value)
    return date.fromisoformat(value[:10])


def rate(good, total):
    return good / total if total else NEUTRAL


def supplier_scores(purchase_orders, receipts, registrations):
    """Return {supplier: {score, on_time, complete, invoice_ok, deliveries, invoices}}."""
    po_by_no = {po["purchase_orderno"]: po for po in purchase_orders}
    stats = {}

    def s(name):
        return stats.setdefault(name, {"deliveries": 0, "on_time": 0,
                                       "invoices": 0, "complete": 0, "invoice_ok": 0})

    for r in receipts:
        po = po_by_no.get(r.get("purchase_orderno"))
        received, promised = to_date(r.get("delivery_date")), to_date(po.get("delivery_date")) if po else None
        if not po or not received or not promised:
            continue
        st = s(po["supplier"])
        st["deliveries"] += 1
        st["on_time"] += received <= promised

    for reg in registrations:
        status = (reg.get("status") or {}).get("Value")
        if status not in ("accepted", "rejected"):
            continue
        po = po_by_no.get(reg.get("purchase_orderno"))
        supplier = reg.get("supplier") or (po["supplier"] if po else None)
        if not supplier:
            continue
        st = s(supplier)
        st["invoices"] += 1
        notes = (reg.get("Notes") or "").lower()
        quantity_problem = status == "rejected" and "quantit" in notes
        other_problem = status == "rejected" and not quantity_problem
        st["complete"] += not quantity_problem
        st["invoice_ok"] += not other_problem

    scores = {}
    for name, st in stats.items():
        on_time = rate(st["on_time"], st["deliveries"])
        complete = rate(st["complete"], st["invoices"])
        invoice_ok = rate(st["invoice_ok"], st["invoices"])
        scores[name] = {
            "score": round((on_time + complete + invoice_ok) / 3, 2),
            "on_time": round(on_time, 2), "complete": round(complete, 2),
            "invoice_ok": round(invoice_ok, 2),
            "deliveries": st["deliveries"], "invoices": st["invoices"],
        }
    return scores


def score_for(scores, supplier):
    """Score of one supplier, or neutral if we have no history at all."""
    return scores.get(supplier, {}).get("score", NEUTRAL)


if __name__ == "__main__":
    data = get_data()
    scores = supplier_scores(data["purchaseorder"], data["receipts"], data["Registration"])
    print(f"{'Supplier':<30}{'score':>6}{'on time':>9}{'complete':>10}{'invoice':>9}{'deliv.':>8}{'inv.':>6}")
    for name, sc in sorted(scores.items(), key=lambda kv: -kv[1]["score"]):
        print(f"{name:<30}{sc['score']:>6}{sc['on_time']:>9}{sc['complete']:>10}"
              f"{sc['invoice_ok']:>9}{sc['deliveries']:>8}{sc['invoices']:>6}")
    print(f"\nSuppliers without history get a neutral score of {NEUTRAL}.")