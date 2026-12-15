"""Betsy's invoice exception check (SOLL 2).

Power Automate does the 3-way match. When an invoice is rejected, Betsy:
1. writes a short message for the manager explaining the problem, and
2. drafts an email to the supplier.
The manager can accept the invoice anyway, edit and approve the email, or do nothing.
Betsy writes one message per rejected invoice (she never repeats herself).

Usage:  python betsy/invoice_check.py          (dry run)
        python betsy/invoice_check.py --send   (save messages in betsy_messages)
"""
import json
import sys

from gateway import create_message, get_data
from llm import ask
from supplier_choice import parse_answer

INVOICE_PROMPT = """An invoice from a supplier was rejected by the automatic 3-way match (PO, goods receipt, invoice).
Write two things and answer with JSON only:
{"message": "short note for the manager (max 3 sentences): what was rejected and why, and what you suggest",
 "email": "short, polite email to the supplier explaining the problem and asking for a corrected invoice or clarification, signed Readers Haven Purchasing"}
Plain text inside the JSON, no markdown
An invoice from a supplier was rejected by the automatic 3-way match (PO, goods receipt, invoice).
You cannot contact the supplier yourself: you only draft the email, the manager decides whether it is sent."""


def rejected_invoices(registrations, purchase_orders, our_suppliers, already_messaged):
    """Rejected invoices from our own suppliers that Betsy has not written about yet."""
    po_by_no = {po["purchase_orderno"]: po for po in purchase_orders}
    found = []
    for reg in registrations:
        if (reg.get("status") or {}).get("Value") != "rejected":
            continue
        invoice_no = reg.get("invoiceno") or reg.get("Title")
        po = po_by_no.get(reg.get("purchase_orderno"))
        supplier = reg.get("supplier") or (po["supplier"] if po else None)
        if supplier not in our_suppliers or invoice_no in already_messaged:
            continue
        found.append({
            "invoice_no": invoice_no,
            "purchase_orderno": reg.get("purchase_orderno"),
            "supplier": supplier,
            "invoice_total": reg.get("total_amount"),
            "po_total": po.get("total_amount") if po else None,
            "reason": reg.get("Notes") or "no reason given",
        })
    return found


def write_message_and_email(invoice):
    """Let the LLM write the manager note and the supplier email. Plain fallback if the AI is unavailable."""
    answer = ask(INVOICE_PROMPT, json.dumps(invoice))
    try:
        parsed = parse_answer(answer)
        return parsed.get("message", ""), parsed.get("email", "")
    except (json.JSONDecodeError, ValueError):
        message = (f"Invoice {invoice['invoice_no']} from {invoice['supplier']} was rejected: "
                   f"{invoice['reason']} (AI unavailable - please check it yourself.)")
        email = (f"Dear {invoice['supplier']},\n\nWe could not process invoice {invoice['invoice_no']} "
                 f"for PO {invoice['purchase_orderno']}: {invoice['reason']}\n"
                 "Could you please check this and send a corrected invoice?\n\n"
                 "Kind regards,\nReaders Haven Purchasing")
        return message, email


if __name__ == "__main__":
    send = "--send" in sys.argv
    data = get_data()
    our_suppliers = {row["field_1"] for row in data["price_list"]}
    already_messaged = {m.get("Title", "").split(" ")[1] for m in data["betsy_messages"]
                        if (m.get("type") or {}).get("Value") == "invoice exception"
                        and len(m.get("Title", "").split(" ")) > 1}
    invoices = rejected_invoices(data["Registration"], data["purchaseorder"], our_suppliers, already_messaged)

    print(f"Invoice exception check: {len(invoices)} new rejected invoice(s)")
    for inv in invoices:
        message, email = write_message_and_email(inv)
        print(f"\nInvoice {inv['invoice_no']} (PO {inv['purchase_orderno']}, {inv['supplier']}): {inv['reason']}")
        print("  Message for the manager:\n  " + message.replace("\n", "\n  "))
        print("  Draft email to the supplier:\n  " + email.replace("\n", "\n  "))
        if send:
            create_message({
                "title": f"Invoice {inv['invoice_no']} rejected",
                "message": message,
                "type": "invoice exception",
                "purchase_orderno": inv["purchase_orderno"],
                "draft_email": email,
            })
            print("  Saved in betsy_messages.")

    if not send:
        print("\nDry run: nothing saved. Add --send to save the messages.")