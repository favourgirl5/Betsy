"""Betsy's gateway to SharePoint.
"""
import os

import requests
from dotenv import load_dotenv

load_dotenv()

GETDATA_URL = os.getenv("BETSY_GETDATA_URL")
CREATEMESSAGE_URL = os.getenv("BETSY_CREATEMESSAGE_URL")
CREATEPO_URL = os.getenv("BETSY_CREATEPO_URL")
WEBSHOP_URL = os.getenv("BETSY_WEBSHOP_URL")
TIMEOUT_SECONDS = 60


def get_data():
    """Fetch books, sales, purchase order lines and receipts via the Betsy_getdata flow."""
    if not GETDATA_URL:
        raise RuntimeError("BETSY_GETDATA_URL is missing in .env")

    response = requests.get(GETDATA_URL, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()  # stop with a clear error if the flow failed
    return response.json()

def create_po(po):
    """Send one draft purchase order to the Create PO flow, which saves it in SharePoint."""
    if not CREATEPO_URL:
        raise RuntimeError("BETSY_CREATEPO_URL is missing in .env")

    response = requests.post(CREATEPO_URL, json=po, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.text

def create_message(message):
    """Send one message for the manager to the Create message flow (betsy_messages list)."""
    if not CREATEMESSAGE_URL:
        raise RuntimeError("BETSY_CREATEMESSAGE_URL is missing in .env")

    response = requests.post(CREATEMESSAGE_URL, json=message, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.text

def webshop(payload):
    """Send one day of webshop activity (sales + new stock levels) to the webshop flow."""
    if not WEBSHOP_URL:
        raise RuntimeError("BETSY_WEBSHOP_URL is missing in .env")

    response = requests.post(WEBSHOP_URL, json=payload, timeout=120)
    response.raise_for_status()
    return response.text

def save_scores(payload):
    """Send new supplier score records to the Save scores flow (supplier scores list)."""
    url = os.getenv("BETSY_SAVESCORES_URL")
    if not url:
        raise RuntimeError("BETSY_SAVESCORES_URL is missing in .env")

    response = requests.post(url, json=payload, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.text

if __name__ == "__main__":
    data = get_data()
    for key, rows in data.items():
        print(f"{key}: {len(rows)} rows")


