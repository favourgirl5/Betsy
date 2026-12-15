"""Betsy's supplier choice: the LLM picks a supplier per flagged title and explains why.

Python gives the facts; the LLM chooses and writes the reason and alternatives.
Guardrail: the choice must be one of the listed suppliers, otherwise Betsy escalates.
Prices always come from the price list, never from the LLM (NFR2).
"""
import json

from gateway import get_data
from llm import ask
from stock_check import check_stock, open_order_isbns
from supplier_options import supplier_options
from supplier_score import score_for, supplier_scores

SYSTEM_PROMPT = """You are Betsy, the purchasing assistant of Readers Haven, a small online bookstore.
You choose one supplier for a book that needs reordering. You only draft; the manager approves.

How to choose:
1. Prefer suppliers that deliver before the stock runs out ("arrives_in_time": true).
   Among those, choose the cheapest unless its price rose sharply.
2. If no supplier arrives in time, choose the fastest one; a small extra cost is acceptable.
3. A price rise above 10% compared to earlier weeks is a warning sign.
4. "reliability_score" (0-1) shows how reliable a supplier has been (on time, complete, correct invoices).
   Prefer reliable suppliers; mention it in your reason when it affects the choice. Below 0.6 is a warning sign.
5. "manager_feedback" is the manager's note on an earlier rejected order for this book. Follow it.
   If it asks for a specific number of copies, add "quantity": <number> to your JSON answer.

Escalate (set "escalate": true) when no supplier arrives in time,
or when the supplier you choose raised its price by more than 10%.

Only choose from the suppliers in the facts. Never invent suppliers or prices.
Answer with JSON only, in this format:
{"supplier": "...", "reason": "one or two sentences for the manager",
 "alternatives": [{"supplier": "...", "why_not": "short reason"}],
 "escalate": true or false, "escalation_reason": "short reason or empty"}"""


def build_facts(result, options, scores=None, feedback=None):
    """The facts Betsy sends to the LLM: only business data, no personal data."""
    return {
        "title": result["title"],
        "days_left": result["days_left"],
        "sells_per_day": result["avg_daily_sales"],
        "urgent": result["urgent"],
        "manager_feedback": feedback,
        "options": [
            {
                "supplier": o["supplier"],
                "price_eur": o["price_cents"] / 100,
                "delivery_days": o["delivery_days"],
                "arrives_in_time": o["arrives_in_time"],
                "price_change_pct": o["price_change_pct"],
                "reliability_score": score_for(scores or {}, o["supplier"]),
            }
            for o in options
        ],
    }


def parse_answer(text):
    """Read the JSON from the LLM answer (it sometimes wraps it in ```json ... ```)."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):]
    return json.loads(text[: text.rfind("}") + 1])


def rule_choice(options, reason):
    """Fallback without AI: cheapest supplier that arrives in time, otherwise the fastest. Always escalated."""
    in_time = [o for o in options if o["arrives_in_time"]]
    chosen = min(in_time, key=lambda o: o["price_cents"]) if in_time else \
        min(options, key=lambda o: (o["delivery_days"], o["price_cents"]))
    return {"supplier": chosen["supplier"], "price_cents": chosen["price_cents"],
            "delivery_days": chosen["delivery_days"], "reason": reason, "alternatives": [],
            "escalate": True, "escalation_reason": "Chosen by a simple rule, not by Betsy's AI - please check"}


def choose_supplier(result, options, scores=None, feedback=None):
    """Ask the LLM for a choice and check it. If the AI is unavailable, fall back to a simple rule."""
    facts = build_facts(result, options, scores, feedback)
    valid_suppliers = {o["supplier"] for o in options}
    answer = ask(SYSTEM_PROMPT, json.dumps(facts))
    if not answer:
        return rule_choice(options, "AI unavailable: cheapest supplier that arrives in time "
                                    "(or the fastest if none does).")
    try:
        choice = parse_answer(answer)
    except (json.JSONDecodeError, ValueError):
        return rule_choice(options, "Betsy could not read the AI answer: simple rule used instead.")

    if choice.get("supplier") not in valid_suppliers:
        return rule_choice(options, f"The AI chose an unknown supplier ({choice.get('supplier')}): "
                                    "simple rule used instead.")

    chosen = next(o for o in options if o["supplier"] == choice["supplier"])
    choice["price_cents"] = chosen["price_cents"]           # price from the price list, not the LLM
    choice["delivery_days"] = chosen["delivery_days"]
    return choice


if __name__ == "__main__":
    data = get_data()
    open_isbns = open_order_isbns(data["po_lines"], data["receipts"], data["purchaseorder"])
    results = check_stock(data["books"], data["sales"], open_isbns, data["price_list"])
    scores = supplier_scores(data["purchaseorder"], data["receipts"], data["Registration"])

    for r in results:
        if not r["needs_reorder"]:
            continue
        options = supplier_options(data["price_list"], r["isbn"], r["days_left"])
        choice = choose_supplier(r, options, scores)
        print(f"\n{r['title']} ({'URGENT' if r['urgent'] else 'REORDER'}, {r['days_left']} days left)")
        if choice["supplier"]:
            print(f"  Choice: {choice['supplier']}  EUR {choice['price_cents'] / 100:.2f}, "
                  f"{choice['delivery_days']} days")
        print(f"  Reason: {choice['reason']}")
        for alt in choice.get("alternatives", []):
            print(f"  Not {alt.get('supplier')}: {alt.get('why_not')}")
        if choice.get("escalate"):
            print(f"  ESCALATE: {choice.get('escalation_reason')}")