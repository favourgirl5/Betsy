"""Betsy's gateway to SharePoint.
"""
import os

import requests
from dotenv import load_dotenv

load_dotenv()

GETDATA_URL = os.getenv("BETSY_GETDATA_URL")
TIMEOUT_SECONDS = 60


def get_data():
    """Fetch books, sales, purchase order lines and receipts via the Betsy_getdata flow."""
    if not GETDATA_URL:
        raise RuntimeError("BETSY_GETDATA_URL is missing in .env")

    response = requests.get(GETDATA_URL, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()  # stop with a clear error if the flow failed
    return response.json()


if __name__ == "__main__":
    data = get_data()
    for key, rows in data.items():
        print(f"{key}: {len(rows)} rows")

    print("First price row:", data["price_list"][0])