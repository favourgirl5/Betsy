"""Betsy's daily run: everything she does in one go, in the order of the SOLL.

1. late_check     open orders past their delivery date -> alert the manager if stock runs low
2. invoice_check  rejected invoices -> explain the problem and draft an email to the supplier
3. draft_po       stock check -> supplier choice -> draft purchase orders for approval

Usage:  python betsy/betsy.py          (saves alerts, messages and drafts in SharePoint)
        python betsy/betsy.py --dry    (dry run: only shows what Betsy would do)
This is the script Windows Task Scheduler runs every morning.
"""
import os
import subprocess
import sys

from stock_check import SIMULATION_DATE

STEPS = ["late_check.py", "invoice_check.py", "draft_po.py", "save_scores.py"]

if __name__ == "__main__":
    dry = "--dry" in sys.argv
    here = os.path.dirname(os.path.abspath(__file__))
    print(f"=== Betsy's daily run for {SIMULATION_DATE}{' (dry run)' if dry else ''} ===")
    for step in STEPS:
        print(f"\n--- {step} ---")
        args = [sys.executable, os.path.join(here, step)] + ([] if dry else ["--send"])
        result = subprocess.run(args)
        if result.returncode != 0:
            print(f"\n{step} failed - Betsy stops here so nothing is done twice. Fix it and run again.")
            sys.exit(result.returncode)
    print("\n=== Done. Check the app for drafts and messages. ===")